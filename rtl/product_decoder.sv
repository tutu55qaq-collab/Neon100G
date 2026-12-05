// XOR is its own inverse. Each stage exchanges two fixed neighbours.
module neon_xor256 #(parameter WIDTH=9)(
    input wire [256*WIDTH-1:0] x,input wire [7:0] selector,output wire [256*WIDTH-1:0] y
);
    wire [256*WIDTH-1:0] stages[0:8];
    assign stages[0]=x; assign y=stages[8];
    for(genvar s=0;s<8;s=s+1) for(genvar j=0;j<256;j=j+1) begin : switch_bit
        assign stages[s+1][j*WIDTH+:WIDTH]=selector[s]?
            stages[s][(j^(1<<s))*WIDTH+:WIDTH]:stages[s][j*WIDTH+:WIDTH];
    end
endmodule

// Complete one-word scheduling reference for the eBCH product. Each folded Chase instance
// visits a full component, writes its extrinsic feedback, and then releases the next component.
module neon_product_decoder #(parameter TAPERED=0,SPAN=0)(
    input wire clk,rst,in_valid,input wire [1023:0] in_llr,output wire in_ready,
    input wire out_ready,output wire out_valid,out_last,output wire [255:0] out_hard,
    output reg word_ok,used_channel_rectangle,output reg [2:0] iterations_used
);
    localparam LOAD=0,SCAN_BEGIN=1,SCAN_READ=2,SCAN_FEED=3,SCAN_WAIT=4,
               COMP_READ=5,COMP_START=6,COMP_WAIT=7,OUT_READ=8,OUT_SEND=9,
               SPAN_START=10,SPAN_FEED=11,SPAN_WAIT=12;
    reg [3:0] state;
    reg [7:0] line;
    reg [1:0] iteration;
    reg col, initial_scan, source_channel, channel_rect;
    reg [255:0] channel_rows,channel_cols,flip_rows,flip_cols;
    wire [255:0] hard_row,comp_hard;
    wire [1023:0] input_soft,comp_ext;
    wire comp_done,comp_ready,scan_done,scan_clean,scan_rect;
    wire [255:0] failed_rows,failed_cols;
    assign in_ready=state==LOAD && !rst;
    assign out_valid=state==OUT_SEND && !rst;
    assign out_last=line==255 && out_valid;
    reg span_applied;
    wire [16:0] row_query,col_query;
    wire span_done,span_accept;
    wire [255:0] span_patch;
    if(SPAN) begin : postpass
        wire [7:0] selected;wire [63:0] positions;wire span_ready;
        if(SPAN>=2) begin : registered
            neon_syndrome_span_pipe #(.LOCAL_VERIFY(SPAN==3)) recovery(clk,rst,state==SPAN_START,state==SPAN_FEED,row_query,col_query,
                span_ready,span_done,span_accept,line,selected,positions);
        end else begin : combinational
            neon_syndrome_span recovery(clk,rst,state==SPAN_START,state==SPAN_FEED,row_query,col_query,
                span_ready,span_done,span_accept,line,selected,positions);
        end
        wire [255:0] partial[0:8];assign partial[0]=0;
        for(genvar j=0;j<8;j=j+1)
            assign partial[j+1]=partial[j]|(selected[j]?(256'd1<<positions[8*j+:8]):256'd0);
        assign span_patch=span_applied?partial[8]:256'd0;
    end else begin assign span_done=0;assign span_accept=0;assign span_patch=0;end
    assign out_hard=hard_row^(flip_rows[line]?flip_cols:256'd0)^span_patch;

    function automatic [3:0] sat_add(input signed [3:0] a,b);
        reg signed [4:0] v;
        begin
            v={a[3],a}+{b[3],b};
            sat_add=v>7?4'h7:v< -7?4'h9:v[3:0];
        end
    endfunction
    wire comp_phase=state==COMP_READ || state==COMP_START || state==COMP_WAIT;
    wire fetch=state==SCAN_READ || state==COMP_READ || state==OUT_READ;
    wire update=state==COMP_WAIT && comp_done && !rst;
    wire load_row=in_valid && in_ready;
    wire [2303:0] fetched,logical_read;
    wire [1279:0] logical_write,bank_write;
    neon_xor256 #(.WIDTH(9)) reorder_read(fetched,line,logical_read);
    neon_xor256 #(.WIDTH(5)) reorder_write(logical_write,line,bank_write);
    for(genvar b=0;b<256;b=b+1) begin : banks
        // At a row or column access the same XOR maps the logical coordinate to bank b.
        wire [7:0] offset=line^b[7:0];
        wire [7:0] addr=comp_phase && col ? offset : line;
        (* ram_style="distributed" *) reg [8:0] cells[0:255];
        reg [8:0] q;
        assign logical_write[5*b+:5]=load_row ? {in_llr[4*b+:4],in_llr[4*b+3]} : {comp_ext[4*b+:4],comp_hard[b]};
        wire [4:0] wr=bank_write[5*b+:5];
        always @(posedge clk) begin
            if(fetch) q<=cells[addr];
            if(load_row) cells[line]<={wr[4:1],4'b0,wr[0]};
            else if(update) cells[addr]<={q[8:5],wr};
        end
        assign fetched[9*b+:9]=q;
        wire [8:0] logical_cell=logical_read[9*b+:9];
        assign input_soft[4*b+:4]=sat_add(logical_cell[8:5],logical_cell[4:1]);
        assign hard_row[b]=source_channel?logical_cell[8]:logical_cell[0];
    end
    wire [7:0] rotate=(line<<5)+(line<<4)+(line<<2)+line+(iteration*8'd17)+(col?8'd7:8'd0);
    neon_chase_component component(clk,rst,state==COMP_START,input_soft,rotate,iteration,TAPERED!=0,
                                  comp_ready,comp_done,comp_hard,comp_ext);
    neon_rectangle_check #(.EXPORT_SYNDROMES(SPAN)) checker_core(clk,rst,state==SCAN_BEGIN,state==SCAN_FEED,
        hard_row,scan_done,scan_clean,scan_rect,failed_rows,failed_cols,line,row_query,col_query);
    always @(posedge clk) begin
        if(rst) begin state<=LOAD; line<=0; end
        else case(state)
            LOAD: if(load_row) begin
                line<=line+1;
                if(line==255) begin
                    state<=SCAN_BEGIN; iteration<=0; col<=0; initial_scan<=1; source_channel<=1;
                    channel_rect<=0;used_channel_rectangle<=0;iterations_used<=0;flip_rows<=0;flip_cols<=0;span_applied<=0;
                end
            end
            SCAN_BEGIN: begin line<=0; state<=SCAN_READ; end
            SCAN_READ: state<=SCAN_FEED;
            SCAN_FEED: begin line<=line+1; state<=line==255?SCAN_WAIT:SCAN_READ; end
            SCAN_WAIT: if(scan_done) begin
                line<=0;
                if(scan_clean) begin word_ok<=1; state<=OUT_READ; end
                else if(initial_scan) begin
                    channel_rect<=scan_rect; channel_rows<=failed_rows; channel_cols<=failed_cols;
                    initial_scan<=0; source_channel<=0; state<=COMP_READ;
                end else if(iteration!=3) begin iteration<=iteration+1; col<=0; state<=COMP_READ; end
                else begin
                    word_ok<=scan_rect || channel_rect;
                    if(scan_rect) begin flip_rows<=failed_rows; flip_cols<=failed_cols; end
                    else if(channel_rect) begin
                        flip_rows<=channel_rows; flip_cols<=channel_cols;
                        source_channel<=1; used_channel_rectangle<=1;
                    end
                    state<=SPAN && !scan_rect && !channel_rect?SPAN_START:OUT_READ;
                end
            end
            COMP_READ: state<=COMP_START;
            COMP_START: if(comp_ready) state<=COMP_WAIT;
            COMP_WAIT: if(comp_done) begin
                line<=line+1;
                if(line==255 && col) begin iterations_used<={1'b0,iteration}+1; state<=SCAN_BEGIN; end
                else begin if(line==255) col<=1; state<=COMP_READ; end
            end
            SPAN_START: begin line<=0;state<=SPAN_FEED;end
            SPAN_FEED: begin line<=line+1;if(line==255) state<=SPAN_WAIT;end
            SPAN_WAIT: if(span_done) begin word_ok<=span_accept;span_applied<=span_accept;state<=OUT_READ;end
            OUT_READ: state<=OUT_SEND;
            OUT_SEND: if(out_ready) begin
                line<=line+1; state<=line==255?LOAD:OUT_READ;
            end
            default: state<=LOAD;
        endcase
    end
endmodule

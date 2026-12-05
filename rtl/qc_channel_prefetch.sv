// Store each incoming 256-lift column once. Its first layer and lift
// rotation are fixed by the parity-check matrix. Each operand register is
// physically connected to just one of eight synchronous read ports.
module neon_qc_channel_prefetch #(parameter C=16,EARLY_ISSUE=0)(
    input wire clk,rst,load,input wire [$clog2(C)-1:0] load_ctx,
    input wire [6:0] pair_index,input wire [2047:0] channel_pair,
    output wire loaded,output wire [$clog2(C)-1:0] loaded_ctx,
    input wire request,input wire [$clog2(C)-1:0] request_ctx,input wire [4:0] request_layer,
    output wire request_ready,output reg valid,output reg [$clog2(C)-1:0] current_ctx,
    output reg [4:0] current_layer,input wire consume,output wire [29695:0] operands,output wire available
);
    `include "rtl/qc_prefetch_map.svh"
    localparam CW=$clog2(C);
    reg [15:0] columns[0:255];
    reg [9:0] reads[0:2047];
    initial begin
        $readmemh("rtl/qc_prefetch_columns.mem",columns);
        $readmemh("rtl/qc_prefetch_reads.mem",reads);
    end
    reg [CW-1:0] write_ctx;
    reg write_valid;
    reg [2:0] source[0:1];
    reg [4:0] write_slot[0:1];
    reg [1023:0] rotated[0:1];
    reg [2:0] complete;
    reg [CW-1:0] complete_ctx[0:2];
    always @(posedge clk) begin
        write_valid<=load && !rst;
        write_ctx<=load_ctx;
        complete<=rst?3'b0:{complete[1:0],load && pair_index==127};
        complete_ctx[0]<=load_ctx;
        complete_ctx[1]<=complete_ctx[0];
        complete_ctx[2]<=complete_ctx[1];
    end
    assign loaded=complete[2],loaded_ctx=complete_ctx[2];
    for(genvar p=0;p<2;p=p+1) begin : rotate_input
        wire [15:0] descriptor=columns[{pair_index,p[0]}];
        wire [1023:0] raw=channel_pair[1024*p+:1024];
        always @(posedge clk) if(load) begin
            source[p]<=descriptor[15:13];
            write_slot[p]<=descriptor[12:8];
            rotated[p]<={raw,raw} >> {descriptor[7:0],2'b00};
        end
    end

    reg busy,final_read;
    reg [2:0] step,last_step;
    // With the lookahead handshake the final BRAM response enters its
    // operand registers on the issue edge. The check samples those registers
    // on the following edge, just like a synchronous unbuffered RAM read.
    assign available=valid || (EARLY_ISSUE && final_read);
    assign request_ready=!busy && (!final_read || (EARLY_ISSUE && consume)) && (!valid || consume);
    always @(posedge clk) begin
        if(rst) begin
            busy<=0;final_read<=0;valid<=0;step<=0;last_step<=0;
            current_ctx<=0;current_layer<=0;
        end else begin
            final_read<=busy && step==last_step;
            if(final_read) valid<=1;
            if(consume) valid<=0;
            if(request && request_ready) begin
                current_ctx<=request_ctx;current_layer<=request_layer;
                step<=0;last_step<=QC_PREFETCH_LAST[3*request_layer+:3];busy<=1;
            end else if(busy) begin
                if(step==last_step) busy<=0;
                else step<=step+1'b1;
            end
        end
    end
    wire [1023:0] returned[0:7];
    wire [4:0] target[0:7];
    for(genvar b=0;b<8;b=b+1) begin : memory_bank
        wire even=write_valid && source[0]==b,odd=write_valid && source[1]==b;
        reg pending;
        reg [CW+4:0] pending_addr;
        reg [1023:0] pending_data;
        wire [CW+4:0] even_addr={write_ctx,write_slot[0]},odd_addr={write_ctx,write_slot[1]};
        // The checked natural column order needs at most one deferred write
        // per bank. A gap can only shorten the queue. The full address stays
        // with a deferred column across a context boundary.
        always @(posedge clk) begin
            if(rst) pending<=0;
            else pending<=(even && odd) || (pending && (even || odd));
            if(even || odd) begin
                pending_addr<=odd?odd_addr:even_addr;
                pending_data<=odd?rotated[1]:rotated[0];
            end
        end
        wire write_enable=!rst && (pending || even || odd);
        wire [CW+4:0] wa=pending?pending_addr:even?even_addr:odd_addr;
        wire [1023:0] wd=pending?pending_data:even?rotated[0]:rotated[1];
        wire [9:0] read_op=reads[256*b+{current_layer,step}];
        wire [CW+4:0] ra={current_ctx,read_op[4:0]};
        (* ram_style="block" *) reg [1023:0] ram[0:32*C-1];
        reg [1023:0] q;
        reg [4:0] destination;
        always @(posedge clk) begin
            if(write_enable) ram[wa]<=wd;
            if(busy && read_op[9:5]!=31) q<=ram[ra];
            destination<=busy && !rst?read_op[9:5]:5'd31;
        end
        assign returned[b]=q,target[b]=destination;
    end
    for(genvar e=0;e<29;e=e+1) begin : operand
        localparam B=QC_PREFETCH_PHYSICAL[3*e+:3];
        reg [1023:0] held;
        always @(posedge clk) if(target[B]==e) held<=returned[B];
        assign operands[1024*e+:1024]=held;
    end
endmodule

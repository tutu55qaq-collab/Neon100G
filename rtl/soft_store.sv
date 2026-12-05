// Row/column transpose store. Each byte is {channel[3:0], extrinsic[3:0]}.
// Data ports are in physical bank order. Access metadata defines the bit coordinate.
module neon_soft_bank #(parameter BANK=0, HALF=0, ULTRA=0, WIDTH=72)(
    input wire clk, we, re, w_col, r_col, w_ctx, r_ctx, w_half, r_half,
    input wire [7:0] w_line, r_line,
    input wire [WIDTH-1:0] wd, output wire [WIDTH-1:0] rd
);
    localparam ABITS=HALF ? 10 : 9;
    function automatic [ABITS-1:0] address(input ctx,col,half,input [7:0] line);
        reg [7:0] row_index;
        begin
            if(HALF) begin
                row_index=col ? {half,(line[6:0]^BANK[6:0])} : line;
                address={ctx,row_index,(col?line[7]:half)};
            end else begin
                row_index=col ? line^BANK[7:0] : line;
                address={ctx,row_index};
            end
        end
    endfunction
    // Keep addresses, enables and the wide data next to the RAM they serve.
    // Each bank has its own control registers to avoid region-wide fabric enables.
    (* dont_touch="true" *) reg [10:0] w_control,r_control;
    (* dont_touch="true" *) reg we_q,re_q;
    reg [WIDTH-1:0] wd_q;
    always @(posedge clk) begin
        w_control<={w_ctx,w_col,w_half,w_line}; r_control<={r_ctx,r_col,r_half,r_line};
        we_q<=we; re_q<=re; wd_q<=wd;
    end
    wire [ABITS-1:0] wa=address(w_control[10],w_control[9],w_control[8],w_control[7:0]);
    wire [ABITS-1:0] ra=address(r_control[10],r_control[9],r_control[8],r_control[7:0]);
    wire [WIDTH-1:0] read_data;
    if(ULTRA) begin : uram
        (* ram_style="ultra" *) reg [WIDTH-1:0] mem[0:(1<<ABITS)-1];
        reg [WIDTH-1:0] q;
        always @(posedge clk) begin
            if(we_q) mem[wa]<=wd_q;
            if(re_q) q<=mem[ra];
        end
        assign read_data=q;
    end else begin : bram
        (* ram_style="block" *) reg [WIDTH-1:0] mem[0:(1<<ABITS)-1];
        reg [WIDTH-1:0] q;
        always @(posedge clk) begin
            if(we_q) mem[wa]<=wd_q;
            if(re_q) q<=mem[ra];
        end
        assign read_data=q;
    end
    reg [WIDTH-1:0] ram_output;
    (* dont_touch="true" *) reg [WIDTH-1:0] fabric_output;
    always @(posedge clk) begin ram_output<=read_data; fabric_output<=ram_output; end
    assign rd=fabric_output;
endmodule

module neon_soft_store(
    input wire clk,rst, we,re,
    input wire [1:0] w_col,r_col,w_ctx,r_ctx,
    input wire [15:0] w_line,r_line,
    input wire w_half,r_half,
    input wire [18431:0] w_full, output wire [18431:0] r_full,
    input wire [8191:0] w_fold, output wire [8191:0] r_fold,
    output reg out_valid
);
    reg [2:0] valid_q;
    always @(posedge clk) begin
        if(rst) begin valid_q<=0;out_valid<=0;end
        else begin valid_q<={valid_q[1:0],re};out_valid<=valid_q[2];end
    end
    for(genvar b=0;b<256;b=b+1) begin : full
        neon_soft_bank #(.BANK(b),.ULTRA(b<32)) bank(clk,we,re,w_col[0],r_col[0],
            w_ctx[0],r_ctx[0],1'b0,1'b0,w_line[7:0],r_line[7:0],w_full[b*72+:72],r_full[b*72+:72]);
    end
    for(genvar b=0;b<128;b=b+1) begin : folded
        neon_soft_bank #(.BANK(b),.HALF(1),.ULTRA(1),.WIDTH(64)) bank(clk,we,re,w_col[1],r_col[1],
            w_ctx[1],r_ctx[1],w_half,r_half,w_line[15:8],r_line[15:8],w_fold[b*64+:64],r_fold[b*64+:64]);
    end
endmodule

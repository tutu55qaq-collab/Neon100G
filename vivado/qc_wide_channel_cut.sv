// First-pass 256-lift channel reads from the exact production bank modules.
// Both raw input columns and every check address remain externally driven.
module neon_qc_wide_channel_cut(
    input wire clk,load,issue,input wire [3:0] load_ctx,ctx,input wire [6:0] pair_index,
    input wire [2047:0] channel_pair,input wire [4:0] layer,output wire [29695:0] received
);
    reg [35:0] plan[0:927];
    initial $readmemh("rtl/qc_link_banks.mem",plan);
    for(genvar b=0;b<29;b=b+1) begin : bank
        wire [35:0] desc=plan[32*b+layer];
        neon_qc_link_channel #(.B(b),.L(256),.C(16),.GB(1)) channel(
            clk,load,load_ctx,pair_index,channel_pair,issue && desc[34],ctx,
            desc[33:26],desc[25:18],1'b0,received[1024*b+:1024]);
    end
endmodule

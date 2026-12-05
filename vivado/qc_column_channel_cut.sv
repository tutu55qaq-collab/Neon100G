// Observe only real incoming-channel reads from the unmodified helper banks.
// Tie off all posterior writes and retain the variable row and lift addresses.
module neon_qc_column_channel_cut(
    input wire clk,load,issue,input wire [1:0] load_ctx,ctx,input wire [6:0] pair_index,
    input wire [2047:0] channel_pair,input wire [4:0] layer,input wire [3:0] grp,
    output wire [4031:0] channel
);
    for(genvar b=0;b<36;b=b+1) begin : columns
        neon_qc_matrix_bank #(.B(b),.L(16),.C(4)) bank(clk,load,load_ctx,pair_index,channel_pair,
            issue,ctx,layer,grp,1'b1,1'b0,2'b0,5'b0,4'b0,3248'b0,channel[112*b+:112]);
    end
endmodule

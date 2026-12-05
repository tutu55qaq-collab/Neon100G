module neon_sum16 #(parameter W=30) (
    input wire clk,
    input wire [16*W-1:0] terms,
    output wire signed [W-1:0] total
);
    wire [16*W-1:0] tree[0:4];
    assign tree[0]=terms;
    for (genvar level=1; level<=4; level=level+1) begin : level_sum
        for (genvar j=0; j<(16>>level); j=j+1) begin : pair
            reg signed [W-1:0] sum;
            always @(posedge clk)
                sum <= $signed(tree[level-1][2*j*W+:W]) + $signed(tree[level-1][(2*j+1)*W+:W]);
            assign tree[level][j*W+:W]=sum;
        end
    end
    assign total=tree[4][0+:W];
endmodule

// Direct 7-tap T/2 matrix FIR with the same eight output instants as neon_fde32_group.
module neon_td7_group #(parameter HARD_DSP=0) (
    input wire clk, rst, in_valid,
    input wire [4*16*12-1:0] samples,
    input wire [4*7*12-1:0] coef_r, coef_i,
    output wire out_valid,
    output reg [4*8*16-1:0] symbols
);
    localparam TAPS=7, SUM_W=30, LATENCY=10+HARD_DSP;
    wire [4*32*12-1:0] window;
    reg [LATENCY-1:0] valid_pipe;
    neon_block_window gather(clk,rst,in_valid,samples,window);
    always @(posedge clk)
        if (rst) valid_pipe<=0;
        else valid_pipe<={valid_pipe[LATENCY-2:0],in_valid};
    assign out_valid=valid_pipe[LATENCY-1];

    for (genvar p=0; p<2; p=p+1) begin : output_polarization
        for (genvar k=0; k<8; k=k+1) begin : output_symbol
            wire [16*SUM_W-1:0] terms_r, terms_i;
            for (genvar q=0; q<2; q=q+1) begin : input_polarization
                for (genvar tap=0; tap<TAPS; tap=tap+1) begin : coefficient
                    localparam POS=16+2*k-tap, H=((2*p+q)*TAPS+tap)*12, TERM=q*TAPS+tap;
                    wire signed [24:0] rr, ii;
                    wire signed [11:0] ar=window[((2*q)*32+POS)*12+:12], ai=window[((2*q+1)*32+POS)*12+:12];
                    if (HARD_DSP) neon_dsp_cmul multiply(clk,ar,ai,coef_r[H+:12],coef_i[H+:12],rr,ii);
                    else neon_complex_mul multiply(clk,ar,ai,coef_r[H+:12],coef_i[H+:12],rr,ii);
                    assign terms_r[TERM*SUM_W+:SUM_W]=rr, terms_i[TERM*SUM_W+:SUM_W]=ii;
                end
            end
            assign terms_r[14*SUM_W+:2*SUM_W]=0, terms_i[14*SUM_W+:2*SUM_W]=0;
            wire signed [SUM_W-1:0] yr, yi;
            wire signed [15:0] qr, qi;
            neon_sum16 #(.W(SUM_W)) sum_real(clk,terms_r,yr);
            neon_sum16 #(.W(SUM_W)) sum_imag(clk,terms_i,yi);
            neon_output_quantizer #(.IW(SUM_W),.SHIFT(10)) quant_real(yr,qr);
            neon_output_quantizer #(.IW(SUM_W),.SHIFT(10)) quant_imag(yi,qi);
            always @(posedge clk) begin
                symbols[((2*p)*8+k)*16+:16]<=qr;
                symbols[((2*p+1)*8+k)*16+:16]<=qi;
            end
        end
    end
endmodule

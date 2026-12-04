// 32-point overlap-save, 16 new T/2 samples per polarization, 8 new DP symbols/beat.
module neon_fde32_group (
    input wire clk, rst, in_valid,
    input wire [4*16*12-1:0] samples,
    // Fixed over one run of input blocks and its drain. Path order XX, XY, YX, YY.
    input wire [4*32*12-1:0] coef_r, coef_i,
    output wire out_valid,
    output reg [4*8*16-1:0] symbols
);
    localparam N=32, HALF=16, FW=18, IW=26, CW=12, LATENCY=53;
    reg [LATENCY-1:0] valid_pipe;
    wire [4*N*12-1:0] window;
    neon_block_window gather(clk,rst,in_valid,samples,window);
    always @(posedge clk)
        if (rst) valid_pipe<=0;
        else valid_pipe<={valid_pipe[LATENCY-2:0],in_valid};
    assign out_valid=valid_pipe[LATENCY-1];

    wire [N*FW-1:0] fr[0:1], fi[0:1];
    for (genvar p=0; p<2; p=p+1) begin : forward_polarization
        wire [N*FW-1:0] xr, xi;
        for (genvar k=0; k<N; k=k+1) begin : extend_sample
            assign xr[k*FW+:FW]=$signed(window[((2*p)*N+k)*12+:12]);
            assign xi[k*FW+:FW]=$signed(window[((2*p+1)*N+k)*12+:12]);
        end
        neon_fft #(.N(N),.W(FW)) forward_fft(clk,xr,xi,fr[p],fi[p]);
    end

    for (genvar p=0; p<2; p=p+1) begin : output_polarization
        wire [HALF*IW-1:0] folded_r, folded_i, time_r, time_i;
        wire signed [IW-1:0] filtered_r[0:N-1], filtered_i[0:N-1];
        for (genvar k=0; k<N; k=k+1) begin : frequency_bin
            wire signed [FW+CW:0] pr[0:1], pi[0:1];
            for (genvar q=0; q<2; q=q+1) begin : matrix_column
                localparam OFFSET=((2*p+q)*N+k)*CW;
                neon_complex_mul #(.AW(FW),.BW(CW)) multiply(
                    clk,fr[q][k*FW+:FW],fi[q][k*FW+:FW],
                    coef_r[OFFSET+:CW],coef_i[OFFSET+:CW],pr[q],pi[q]);
            end
            wire signed [FW+CW+1:0] sum_r=pr[0]+pr[1], sum_i=pi[0]+pi[1];
            reg signed [IW-1:0] yr, yi;
            always @(posedge clk) begin yr<=sum_r >>> 10; yi<=sum_i >>> 10; end
            assign filtered_r[k]=yr, filtered_i[k]=yi;
        end
        // Even-time samples of IFFT32 follow from IFFT16 applied to the sum
        // of the two spectral halves. Normalization is still 1/32.
        for (genvar k=0; k<HALF; k=k+1) begin : decimate_by_two
            reg signed [IW-1:0] ar, ai;
            always @(posedge clk) begin
                ar<=filtered_r[k]+filtered_r[k+HALF];
                ai<=filtered_i[k]+filtered_i[k+HALF];
            end
            assign folded_r[k*IW+:IW]=ar, folded_i[k*IW+:IW]=ai;
        end
        neon_fft #(.N(HALF),.W(IW),.INVERSE(1)) inverse_fft(clk,folded_r,folded_i,time_r,time_i);
        // Discard the overlap: the first eight decimated samples of the result.
        for (genvar k=0; k<8; k=k+1) begin : output_symbol
            wire signed [15:0] yr, yi;
            neon_output_quantizer #(.IW(IW),.SHIFT(5)) qr(time_r[(k+8)*IW+:IW],yr);
            neon_output_quantizer #(.IW(IW),.SHIFT(5)) qi(time_i[(k+8)*IW+:IW],yi);
            always @(posedge clk) begin
                symbols[((2*p)*8+k)*16+:16]<=yr;
                symbols[((2*p+1)*8+k)*16+:16]<=yi;
            end
        end
    end
endmodule

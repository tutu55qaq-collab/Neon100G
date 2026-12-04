// One beat contains 8 new DP-QPSK symbols after phase/polarization recovery.
module neon_llr_demap (
    input wire clk, rst, in_valid,
    input wire [4*8*16-1:0] symbols,
    input wire [15:0] gain_x, gain_y,
    output wire out_valid,
    output reg [8*4*4-1:0] llrs
);
    // gain / 4096 expresses quantizer units per signed I/Q input count.
    reg [3:0] valid_pipe;
    always @(posedge clk)
        if (rst) valid_pipe<=0;
        else valid_pipe<={valid_pipe[2:0],in_valid};
    assign out_valid=valid_pipe[3];

    for (genvar c=0; c<4; c=c+1) begin : component
        for (genvar k=0; k<8; k=k+1) begin : symbol
            reg signed [15:0] sample_q;
            reg signed [16:0] gain_q;
            reg signed [32:0] product, rounded;
            wire [15:0] gain=(c<2) ? gain_x : gain_y;
            always @(posedge clk) begin
                sample_q <= symbols[(c*8+k)*16+:16];
                gain_q <= $signed({1'b0,gain});
                product <= sample_q * gain_q;
                // Round half away from zero. Reserve -8, saturate symmetrically.
                rounded <= (product + 33'sd2048 - (product<0 ? 33'sd1 : 33'sd0)) >>> 12;
                if (rounded>7) llrs[(k*4+c)*4+:4] <= 4'sd7;
                else if (rounded< -7) llrs[(k*4+c)*4+:4] <= -4'sd7;
                else llrs[(k*4+c)*4+:4] <= rounded[3:0];
            end
        end
    end
endmodule

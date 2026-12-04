// Four pipeline registers, three real products. Output is full-precision signed.
module neon_complex_mul #(parameter AW=12, BW=12) (
    input wire clk,
    input wire signed [AW-1:0] ar, ai,
    input wire signed [BW-1:0] br, bi,
    output reg signed [AW+BW:0] pr, pi
);
    reg signed [AW-1:0] ar_q, ai_q;
    reg signed [BW-1:0] br_q, bi_q;
    reg signed [AW:0] a_sum;
    reg signed [BW:0] b_sum;
    (* use_dsp="yes" *) reg signed [AW+BW-1:0] rr, ii;
    (* use_dsp="yes" *) reg signed [AW+BW+1:0] sum_product;
    reg signed [AW+BW:0] real_q;
    reg signed [AW+BW+1:0] imag_partial;
    reg signed [AW+BW-1:0] ii_q;

    always @(posedge clk) begin
        ar_q <= ar;
        ai_q <= ai;
        br_q <= br;
        bi_q <= bi;
        a_sum <= ar + ai;
        b_sum <= br + bi;
        rr <= ar_q * br_q;
        ii <= ai_q * bi_q;
        sum_product <= a_sum * b_sum;
        real_q <= rr - ii;
        imag_partial <= sum_product - rr;
        ii_q <= ii;
        pr <= real_q;
        pi <= imag_partial - ii_q;
    end
endmodule

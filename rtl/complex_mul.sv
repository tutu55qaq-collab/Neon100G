// A shared product has a named, preserved boundary so synthesis cannot clone it
// when fusing downstream additions into independent DSP multiply-accumulates.
(* keep_hierarchy="yes" *)
module neon_real_product #(parameter AW=12, BW=12) (
    input wire clk,
    input wire signed [AW-1:0] a,
    input wire signed [BW-1:0] b,
    output reg signed [AW+BW-1:0] product
);
    reg signed [AW-1:0] a_q;
    reg signed [BW-1:0] b_q;
    always @(posedge clk) begin
        a_q <= a;
        b_q <= b;
        product <= a_q * b_q;
    end
endmodule

// Four pipeline registers, three real products. Output is full-precision signed.
module neon_complex_mul #(parameter AW=12, BW=12) (
    input wire clk,
    input wire signed [AW-1:0] ar, ai,
    input wire signed [BW-1:0] br, bi,
    output reg signed [AW+BW:0] pr, pi
);
    wire signed [AW:0] a_sum=ar+ai;
    wire signed [BW:0] b_sum=br+bi;
    wire signed [AW+BW-1:0] rr, ii;
    wire signed [AW+BW+1:0] sum_product;
    neon_real_product #(.AW(AW),.BW(BW)) real_product(clk,ar,br,rr);
    neon_real_product #(.AW(AW),.BW(BW)) imag_product(clk,ai,bi,ii);
    neon_real_product #(.AW(AW+1),.BW(BW+1)) cross_product(clk,a_sum,b_sum,sum_product);

    (* use_dsp="no" *) reg signed [AW+BW:0] real_q;
    (* use_dsp="no" *) reg signed [AW+BW+1:0] imag_partial;
    reg signed [AW+BW-1:0] ii_q;
    always @(posedge clk) begin
        real_q <= rr - ii;
        imag_partial <= sum_product - rr;
        ii_q <= ii;
        pr <= real_q;
        pi <= imag_partial - ii_q;
    end
endmodule

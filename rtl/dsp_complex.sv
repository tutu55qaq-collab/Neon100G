// Five stages for (ar+j ai)*(br+j bi), one new product each clock.
// The shared M register feeds the two local C registers on the same cycle.
module neon_dsp_term #(
    parameter SUB_PRE=0, SUB_PRODUCT=0, ADD_C=0
) (
    input wire clk,
    input wire signed [26:0] a, d,
    input wire signed [17:0] b,
    input wire signed [47:0] c,
    output wire signed [47:0] p
);
    DSP48E2 #(
        .AMULTSEL("AD"), .BMULTSEL("B"), .PREADDINSEL("A"),
        .AREG(1), .ACASCREG(1), .DREG(1), .ADREG(1),
        .BREG(2), .BCASCREG(2), .MREG(1), .PREG(ADD_C), .CREG(ADD_C),
        .INMODEREG(0), .OPMODEREG(0), .ALUMODEREG(0),
        .CARRYINREG(0), .CARRYINSELREG(0), .USE_MULT("MULTIPLY")
    ) mac (
        .CLK(clk), .A({{3{a[26]}},a}), .D(d), .B(b), .C(c), .P(p),
        .INMODE(SUB_PRE ? 5'b01100 : 5'b00100),
        .OPMODE(ADD_C ? 9'b000110101 : 9'b000000101),
        .ALUMODE(SUB_PRODUCT ? 4'b0011 : 4'b0000),
        .CARRYIN(1'b0), .CARRYINSEL(3'b0), .ACIN(30'b0), .BCIN(18'b0),
        .PCIN(48'b0), .CARRYCASCIN(1'b0), .MULTSIGNIN(1'b0),
        .CEA1(1'b1), .CEA2(1'b1), .CEB1(1'b1), .CEB2(1'b1), .CED(1'b1),
        .CEAD(1'b1), .CEM(1'b1), .CEP(ADD_C != 0), .CEC(ADD_C != 0),
        .CEINMODE(1'b1), .CEALUMODE(1'b1), .CECTRL(1'b1), .CECARRYIN(1'b1),
        .RSTA(1'b0), .RSTB(1'b0), .RSTC(1'b0), .RSTD(1'b0),
        .RSTM(1'b0), .RSTP(1'b0), .RSTCTRL(1'b0), .RSTINMODE(1'b0),
        .RSTALLCARRYIN(1'b0), .RSTALUMODE(1'b0)
    );
endmodule

module neon_dsp_cmul #(parameter AW=12, BW=12) (
    input wire clk,
    input wire signed [AW-1:0] ar, ai,
    input wire signed [BW-1:0] br, bi,
    output wire signed [AW+BW:0] pr, pi
);
    // Both operands must fit the 18-bit DSP B input. Each sum uses the 27-bit preadder.
    wire signed [26:0] ar_w=ar, ai_w=ai;
    wire signed [17:0] br_w=br;
    reg signed [AW-1:0] ar_q, ai_q;
    reg signed [BW-1:0] br_q, bi_q;
    always @(posedge clk) begin
        ar_q<=ar; ai_q<=ai; br_q<=br; bi_q<=bi;
    end
    wire signed [26:0] c_w=br_q, d_w=bi_q;
    wire signed [17:0] a_w=ar_q, b_w=ai_q;
    wire signed [47:0] common_p, real_p, imag_p;
    neon_dsp_term shared(clk,ar_w,ai_w,br_w,48'sd0,common_p);
    neon_dsp_term #(.ADD_C(1),.SUB_PRODUCT(1)) real_term(clk,c_w,d_w,b_w,common_p,real_p);
    neon_dsp_term #(.ADD_C(1),.SUB_PRE(1)) imag_term(clk,c_w,d_w,a_w,common_p,imag_p);
    assign pr=real_p[AW+BW:0], pi=imag_p[AW+BW:0];
endmodule

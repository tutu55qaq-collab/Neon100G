// The static graph schedule reuses each address exactly when its previous
// owner is consumed. Two independent 18-bit posterior streams share one
// physical block in disjoint address ranges, both advancing every clock.
module neon_qc_recycling_ram(input wire clk,enable,input wire [9:0] a,b,
    input wire [17:0] next_a,next_b,output wire [17:0] prior_a,prior_b);
    RAMB18E2 #(.CLOCK_DOMAINS("COMMON"),.DOA_REG(0),.DOB_REG(0),
        .READ_WIDTH_A(18),.WRITE_WIDTH_A(18),.READ_WIDTH_B(18),.WRITE_WIDTH_B(18),
        .WRITE_MODE_A("READ_FIRST"),.WRITE_MODE_B("READ_FIRST")) ram(
        .CLKARDCLK(clk),.CLKBWRCLK(clk),.ADDRARDADDR({a,4'd0}),.ADDRBWRADDR({b,4'd0}),
        .DINADIN(next_a[15:0]),.DINPADINP(next_a[17:16]),.DINBDIN(next_b[15:0]),.DINPBDINP(next_b[17:16]),
        .DOUTADOUT(prior_a[15:0]),.DOUTPADOUTP(prior_a[17:16]),.DOUTBDOUT(prior_b[15:0]),.DOUTPBDOUTP(prior_b[17:16]),
        .ENARDEN(enable),.ENBWREN(enable),.WEA(2'b11),.WEBWE(4'b0011),.SLEEP(1'b0),
        .ADDRENA(1'b1),.ADDRENB(1'b1),.REGCEAREGCE(1'b1),.REGCEB(1'b1),
        .RSTRAMARSTRAM(1'b0),.RSTRAMB(1'b0),.RSTREGARSTREG(1'b0),.RSTREGB(1'b0),
        .CASDIMUXA(1'b0),.CASDIMUXB(1'b0),.CASDOMUXA(1'b0),.CASDOMUXB(1'b0),
        .CASDOMUXEN_A(1'b0),.CASDOMUXEN_B(1'b0),.CASOREGIMUXA(1'b0),.CASOREGIMUXB(1'b0),
        .CASOREGIMUXEN_A(1'b0),.CASOREGIMUXEN_B(1'b0),.CASDINA(16'd0),.CASDINB(16'd0),.CASDINPA(2'd0),.CASDINPB(2'd0));
endmodule

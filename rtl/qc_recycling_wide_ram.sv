// One 512 x 72 full block substitutes for a short shared-address UltraRAM.
module neon_qc_recycling_wide_ram #(parameter LOW=1,parameter [83:0] LONG_READ=0)(
    input wire clk,run,input wire [6:0] future_phase,input wire [10:0] future_cursor,
    input wire [71:0] new_word,output wire [71:0] previous
);
    reg [8:0] w0,w1,w2,r0,r1,r2,offset;
    always @(posedge clk) begin
        w0<=future_cursor[8:0];w1<=w0;w2<=w1;
        offset<=LONG_READ[future_phase] ? LOW+84 : LOW;
        r0<=future_cursor[8:0];r1<=r0-offset;r2<=r1;
    end
    RAMB36E2 #(.CLOCK_DOMAINS("COMMON"),.DOA_REG(0),.DOB_REG(0),
        .READ_WIDTH_A(72),.WRITE_WIDTH_A(0),.READ_WIDTH_B(0),.WRITE_WIDTH_B(72),
        .WRITE_MODE_A("READ_FIRST"),.WRITE_MODE_B("READ_FIRST")) ram(
        .CLKARDCLK(clk),.CLKBWRCLK(clk),.ADDRARDADDR({r2,6'd0}),.ADDRBWRADDR({w2,6'd0}),
        .DINADIN(new_word[31:0]),.DINPADINP(new_word[35:32]),.DINBDIN(new_word[67:36]),.DINPBDINP(new_word[71:68]),
        .DOUTADOUT(previous[31:0]),.DOUTPADOUTP(previous[35:32]),.DOUTBDOUT(previous[67:36]),.DOUTPBDOUTP(previous[71:68]),
        .ENARDEN(run),.ENBWREN(run),.WEA(4'b0000),.WEBWE(8'hff),.SLEEP(1'b0),
        .ADDRENA(1'b1),.ADDRENB(1'b1),.REGCEAREGCE(1'b1),.REGCEB(1'b1),
        .RSTRAMARSTRAM(1'b0),.RSTRAMB(1'b0),.RSTREGARSTREG(1'b0),.RSTREGB(1'b0),
        .CASDIMUXA(1'b0),.CASDIMUXB(1'b0),.CASDOMUXA(1'b0),.CASDOMUXB(1'b0),
        .CASDOMUXEN_A(1'b0),.CASDOMUXEN_B(1'b0),.CASOREGIMUXA(1'b0),.CASOREGIMUXB(1'b0),
        .CASOREGIMUXEN_A(1'b0),.CASOREGIMUXEN_B(1'b0),.CASDINA(32'd0),.CASDINB(32'd0),.CASDINPA(4'd0),.CASDINPB(4'd0),
        .INJECTDBITERR(1'b0),.INJECTSBITERR(1'b0),.CASINDBITERR(1'b0),.CASINSBITERR(1'b0));
endmodule

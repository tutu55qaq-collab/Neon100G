// Same 8-symbol service unit and coefficient order as the wide radix-2 baseline.
module neon_fde_mixed_group #(parameter W=12, S4=1, S2=1, S32=1, SF=1, SI4=0, SI16=1) (
    input wire clk,rst,in_valid,
    input wire [767:0] samples,
    input wire [1535:0] coef_r,coef_i,
    output wire out_valid,output reg [511:0] symbols
);
    localparam PRODUCT=W+13, LATENCY=1+18+5+3+11+1;
    wire [4*32*12-1:0] window;
    reg [LATENCY-1:0] valid_pipe;
    neon_block_window gather(clk,rst,in_valid,samples,window);
    always @(posedge clk)
        if(rst) valid_pipe<=0; else valid_pipe<={valid_pipe[LATENCY-2:0],in_valid};
    assign out_valid=valid_pipe[LATENCY-1];
    wire [32*W-1:0] fr[0:1],fi[0:1];
    for(genvar q=0;q<2;q=q+1) begin : forward_polarization
        wire [32*W-1:0] ar,ai;
        for(genvar k=0;k<32;k=k+1) begin
            assign ar[k*W+:W]=$signed(window[(q*64+k)*12+:12]);
            assign ai[k*W+:W]=$signed(window[(q*64+32+k)*12+:12]);
        end
        neon_mixed_fft #(.N(32),.W(W),.S4(S4),.S2(S2),.SLAST(S32)) forward_fft(clk,ar,ai,fr[q],fi[q]);
    end
    for(genvar p=0;p<2;p=p+1) begin : output_polarization
        wire [16*W-1:0] folded_r,folded_i,tr,ti;
        for(genvar k=0;k<16;k=k+1) begin : folded_bin
            wire signed [PRODUCT-1:0] pr[0:3],pi[0:3];
            for(genvar j=0;j<4;j=j+1) begin : matrix
                localparam Q=j%2,H=k+16*(j/2),OFFSET=((2*p+Q)*32+H)*12;
                neon_dsp_cmul #(.AW(W),.BW(12)) multiply(clk,fr[Q][H*W+:W],fi[Q][H*W+:W],
                    coef_r[OFFSET+:12],coef_i[OFFSET+:12],pr[j],pi[j]);
            end
            reg signed [PRODUCT:0] r0,r1,i0,i1;
            reg signed [PRODUCT+1:0] sr,si;
            wire signed [W-1:0] vr,vi;
            reg signed [W-1:0] qr,qi;
            neon_rne #(.IW(PRODUCT+2),.OW(W),.SHIFT(10+SF)) norm_r(sr,vr),norm_i(si,vi);
            always @(posedge clk) begin
                r0<=pr[0]+pr[1]; r1<=pr[2]+pr[3]; i0<=pi[0]+pi[1]; i1<=pi[2]+pi[3];
                sr<=r0+r1; si<=i0+i1; qr<=vr; qi<=vi;
            end
            assign folded_r[k*W+:W]=qr,folded_i[k*W+:W]=qi;
        end
        neon_mixed_fft #(.N(16),.W(W),.S4(SI4),.SLAST(SI16)) inverse_fft(clk,folded_r,folded_i,tr,ti);
        for(genvar k=0;k<8;k=k+1) begin
            always @(posedge clk) begin
                symbols[(p*16+k)*16+:16]<=$signed(tr[(k+8)*W+:W]);
                symbols[(p*16+8+k)*16+:16]<=$signed(ti[(k+8)*W+:W]);
            end
        end
    end
endmodule

module neon_fde12_group(input wire clk,rst,in_valid,input wire [767:0] samples,
    input wire [1535:0] coef_r,coef_i,output wire out_valid,output wire [511:0] symbols);
    neon_fde_mixed_group core(.*);
endmodule

module neon_fde14_group(input wire clk,rst,in_valid,input wire [767:0] samples,
    input wire [1535:0] coef_r,coef_i,output wire out_valid,output wire [511:0] symbols);
    neon_fde_mixed_group #(.W(14),.S4(0),.S2(0),.S32(1),.SF(1),.SI4(1),.SI16(2)) core(.*);
endmodule

module neon_td7_hard_group(input wire clk,rst,in_valid,input wire [767:0] samples,
    input wire [335:0] coef_r,coef_i,output wire out_valid,output wire [511:0] symbols);
    neon_td7_group #(.HARD_DSP(1)) core(.*);
endmodule

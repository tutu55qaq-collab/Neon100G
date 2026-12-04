// Parallel radix-2 DIT FFT. The inverse is unnormalized. Twiddles are Q2.12.
module neon_butterfly #(parameter W=18, KR=4096, KI=0) (
    input wire clk,
    input wire signed [W-1:0] ar, ai, br, bi,
    output reg signed [W-1:0] plus_r, plus_i, minus_r, minus_i
);
    reg signed [W-1:0] a_r[0:3], a_i[0:3];
    wire signed [W-1:0] vr, vi;
    if (KR==0 || KI==0) begin : unit_rotation
        reg signed [W-1:0] rx[0:3], ix[0:3];
        always @(posedge clk) begin
            if (KR==4096) begin rx[0]<=br; ix[0]<=bi; end
            else if (KR==-4096) begin rx[0]<=-br; ix[0]<=-bi; end
            else if (KI==4096) begin rx[0]<=-bi; ix[0]<=br; end
            else begin rx[0]<=bi; ix[0]<=-br; end
            for (integer j=1; j<4; j=j+1) begin rx[j]<=rx[j-1]; ix[j]<=ix[j-1]; end
        end
        assign vr=rx[3], vi=ix[3];
    end else begin : complex_rotation
        wire signed [W+14:0] rr, ii;
        localparam signed [13:0] CR=KR, CI=KI;
        neon_complex_mul #(.AW(W),.BW(14)) rot(clk,br,bi,CR,CI,rr,ii);
        assign vr=rr >>> 12, vi=ii >>> 12;
    end
    always @(posedge clk) begin
        a_r[0]<=ar; a_i[0]<=ai;
        for (integer j=1; j<4; j=j+1) begin a_r[j]<=a_r[j-1]; a_i[j]<=a_i[j-1]; end
        plus_r<=a_r[3]+vr; plus_i<=a_i[3]+vi;
        minus_r<=a_r[3]-vr; minus_i<=a_i[3]-vi;
    end
endmodule

module neon_fft #(parameter N=32, W=18, INVERSE=0) (
    input wire clk,
    input wire [N*W-1:0] in_r, in_i,
    output wire [N*W-1:0] out_r, out_i
);
    localparam LEVELS=$clog2(N);
    // The implementation uses N=16 and N=32. Quarter-wave constants for 32 points.
    function automatic integer cosine(input integer addr);
        integer k, folded, mag;
        begin
            k=addr & 31;
            folded=k & 15;
            if (folded>8) folded=16-folded;
            case (folded)
                0: mag=4096; 1: mag=4017; 2: mag=3784; 3: mag=3406;
                4: mag=2896; 5: mag=2276; 6: mag=1567; 7: mag=799;
                default: mag=0;
            endcase
            cosine=(k>8 && k<24) ? -mag : mag;
        end
    endfunction
    function automatic integer reverse_bits(input integer value);
        begin
            reverse_bits=0;
            for (integer i=0; i<LEVELS; i=i+1)
                reverse_bits=(reverse_bits<<1) | ((value>>i)&1);
        end
    endfunction

    wire [N*W-1:0] re[0:LEVELS], im[0:LEVELS];
    for (genvar k=0; k<N; k=k+1) begin : reorder
        assign re[0][k*W+:W]=in_r[reverse_bits(k)*W+:W];
        assign im[0][k*W+:W]=in_i[reverse_bits(k)*W+:W];
    end
    for (genvar level=0; level<LEVELS; level=level+1) begin : stage
        localparam HALF=1<<level;
        for (genvar k=0; k<N/2; k=k+1) begin : pair
            localparam A=(k/HALF)*2*HALF+(k%HALF), B=A+HALF;
            localparam TW=(k%HALF)*32/(2*HALF);
            localparam KR=cosine(TW), KI=(INVERSE?1:-1)*cosine(8-TW);
            neon_butterfly #(.W(W),.KR(KR),.KI(KI)) u_butterfly(
                clk,re[level][A*W+:W],im[level][A*W+:W],re[level][B*W+:W],im[level][B*W+:W],
                re[level+1][A*W+:W],im[level+1][A*W+:W],re[level+1][B*W+:W],im[level+1][B*W+:W]);
        end
    end
    assign out_r=re[LEVELS], out_i=im[LEVELS];
endmodule

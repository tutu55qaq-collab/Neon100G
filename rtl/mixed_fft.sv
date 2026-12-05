// Signed convergent rounding. Full precision is kept through an addition or multiply.
module neon_rne #(parameter IW=16, OW=12, SHIFT=1, CLAMP=1) (
    input wire signed [IW-1:0] x, output wire signed [OW-1:0] y
);
    wire signed [IW:0] ext=x;
    wire signed [IW:0] value;
    if (SHIFT==0) assign value=ext;
    else begin
        wire low_more;
        if (SHIFT==1) assign low_more=1'b0;
        else assign low_more=|x[SHIFT-2:0];
        wire up=x[SHIFT-1] && (low_more || x[SHIFT]);
        assign value=(ext >>> SHIFT)+$signed({1'b0,up});
    end
    localparam signed [OW-1:0] HI={1'b0,{(OW-1){1'b1}}}, LO={1'b1,{(OW-1){1'b0}}};
    if (CLAMP && IW-SHIFT>=OW)
        assign y=value>HI ? HI : value<LO ? LO : value;
    else assign y=value;
endmodule

module neon_pipe #(parameter W=12, STAGES=5) (
    input wire clk, input wire [W-1:0] x, output wire [W-1:0] y
);
    reg [W-1:0] q[0:STAGES-1];
    always @(posedge clk) begin
        q[0]<=x;
        for(integer s=1;s<STAGES;s=s+1) q[s]<=q[s-1];
    end
    assign y=q[STAGES-1];
endmodule

// Exact Q2.12 twiddles at multiples of 2*pi/32. Output carry bit allows |r|>1.
module neon_turn32 #(parameter W=12, INDEX=0) (
    input wire clk, input wire signed [W-1:0] r,i,
    output wire signed [W:0] yr,yi
);
    function automatic integer cosine(input integer arg);
        integer k,j,a;
        begin
            k=arg & 31; j=k & 15;
            if (j>8) j=16-j;
            case(j)
                0:a=4096; 1:a=4017; 2:a=3784; 3:a=3406;
                4:a=2896; 5:a=2276; 6:a=1567; 7:a=799; default:a=0;
            endcase
            cosine=(k>8 && k<24) ? -a : a;
        end
    endfunction
    localparam K=INDEX & 31, CR=cosine(K), CI=cosine(8-K);
    if ((K%8)==0) begin : quadrant
        wire signed [W:0] a=r,b=i;
        wire signed [W:0] tr=(K==0)?a:(K==8)?-b:(K==16)?-a:b;
        wire signed [W:0] ti=(K==0)?b:(K==8)?a:(K==16)?-b:-a;
        neon_pipe #(.W(2*(W+1))) align(clk,{tr,ti},{yr,yi});
    end else if ((K%4)==0) begin : eighth
        // 2896 / 4096 = 181 / 256. Three constant shift/add steps: 5x, 11x, 181x.
        for(genvar c=0;c<2;c=c+1) begin : component
            wire signed [W+1:0] a=r,b=i;
            reg signed [W+1:0] v,v_d;
            reg signed [W+4:0] five,five_d;
            reg signed [W+5:0] eleven;
            reg signed [W+9:0] weighted;
            reg signed [W:0] result;
            wire signed [W:0] rounded;
            neon_rne #(.IW(W+10),.OW(W+1),.SHIFT(8),.CLAMP(0)) scale(weighted,rounded);
            always @(posedge clk) begin
                if(c==0) v<=((CR>0)?a:-a)+((CI>0)?-b:b);
                else v<=((CI>0)?a:-a)+((CR>0)?b:-b);
                five<=(v<<<2)+v; v_d<=v;
                eleven<=(five<<<1)+v_d; five_d<=five;
                weighted<=(eleven<<<4)+five_d;
                result<=rounded;
            end
            if(c==0) assign yr=result;
            else assign yi=result;
        end
    end else begin : nontrivial
        localparam signed [13:0] C=CR,D=CI;
        wire signed [W+14:0] pr,pi;
        neon_dsp_cmul #(.AW(W),.BW(14)) rot(clk,r,i,C,D,pr,pi);
        neon_rne #(.IW(W+15),.OW(W+1),.SHIFT(12),.CLAMP(0)) qr(pr,yr),qi(pi,yi);
    end
endmodule

module neon_radix4 #(parameter W=12,IW=12,INVERSE=0,SHIFT=0) (
    input wire clk, input wire [4*IW-1:0] xr,xi, output wire [4*W-1:0] yr,yi
);
    wire signed [IW-1:0] r[0:3],i[0:3];
    for(genvar n=0;n<4;n=n+1) begin
        assign r[n]=xr[n*IW+:IW],i[n]=xi[n*IW+:IW];
    end
    reg signed [IW:0] er,ei,dr,di,orr,oi,br,bi;
    always @(posedge clk) begin
        er<=r[0]+r[2]; ei<=i[0]+i[2]; dr<=r[0]-r[2]; di<=i[0]-i[2];
        orr<=r[1]+r[3]; oi<=i[1]+i[3];
        br<=INVERSE ? i[3]-i[1] : i[1]-i[3];
        bi<=INVERSE ? r[1]-r[3] : r[3]-r[1];
    end
    for(genvar k=0;k<4;k=k+1) begin : output_bin
        wire signed [IW:0] lr=(k%2==0)?er:dr,li=(k%2==0)?ei:di;
        wire signed [IW:0] rr=(k%2==0)?orr:br,ri=(k%2==0)?oi:bi;
        reg signed [IW+1:0] sr,si;
        wire signed [W-1:0] vr,vi;
        reg signed [W-1:0] qr,qi;
        neon_rne #(.IW(IW+2),.OW(W),.SHIFT(SHIFT)) reduce_r(sr,vr),reduce_i(si,vi);
        always @(posedge clk) begin
            sr<=(k<2)?lr+rr:lr-rr; si<=(k<2)?li+ri:li-ri;
            qr<=vr; qi<=vi;
        end
        assign yr[k*W+:W]=qr,yi[k*W+:W]=qi;
    end
endmodule

module neon_radix8 #(parameter W=12,S4=1,S2=1) (
    input wire clk, input wire [8*W-1:0] xr,xi, output wire [8*W-1:0] yr,yi
);
    wire [4*W-1:0] fr[0:1],fi[0:1];
    for(genvar j=0;j<2;j=j+1) begin : four_point
        wire [4*W-1:0] ar,ai;
        for(genvar k=0;k<4;k=k+1) begin
            assign ar[k*W+:W]=xr[(2*k+j)*W+:W],ai[k*W+:W]=xi[(2*k+j)*W+:W];
        end
        neon_radix4 #(.W(W),.IW(W),.SHIFT(S4)) fft(clk,ar,ai,fr[j],fi[j]);
    end
    for(genvar k=0;k<4;k=k+1) begin : combine
        wire signed [W-1:0] ar,ai;
        wire signed [W:0] br,bi;
        neon_pipe #(.W(2*W)) delay(clk,{fr[0][k*W+:W],fi[0][k*W+:W]},{ar,ai});
        neon_turn32 #(.W(W),.INDEX(-4*k)) rot(clk,fr[1][k*W+:W],fi[1][k*W+:W],br,bi);
        for(genvar half=0;half<2;half=half+1) begin : branch
            reg signed [W+1:0] sr,si;
            reg [W-1:0] rr,ii;
            wire signed [W-1:0] vr,vi;
            neon_rne #(.IW(W+2),.OW(W),.SHIFT(S2)) qr(sr,vr),qi(si,vi);
            always @(posedge clk) begin
                sr<=half ? ar-br : ar+br; si<=half ? ai-bi : ai+bi;
                rr<=vr; ii<=vi;
            end
            assign yr[(k+4*half)*W+:W]=rr,yi[(k+4*half)*W+:W]=ii;
        end
    end
endmodule

// N=32 forward: four FFT8 then eight radix-4 butterflies.
// N=16 inverse: four FFT4 then four radix-4 butterflies.
module neon_mixed_fft #(parameter N=32,W=12,S4=1,S2=1,SLAST=1) (
    input wire clk, input wire [N*W-1:0] xr,xi, output wire [N*W-1:0] yr,yi
);
    localparam M=N/4;
    wire [M*W-1:0] fr[0:3],fi[0:3];
    for(genvar j=0;j<4;j=j+1) begin : subtransform
        wire [M*W-1:0] ar,ai;
        for(genvar k=0;k<M;k=k+1) begin
            assign ar[k*W+:W]=xr[(4*k+j)*W+:W],ai[k*W+:W]=xi[(4*k+j)*W+:W];
        end
        if(N==32) neon_radix8 #(.W(W),.S4(S4),.S2(S2)) fft(clk,ar,ai,fr[j],fi[j]);
        else neon_radix4 #(.W(W),.IW(W),.INVERSE(1),.SHIFT(S4)) fft(clk,ar,ai,fr[j],fi[j]);
    end
    for(genvar k=0;k<M;k=k+1) begin : frequency
        wire [4*(W+1)-1:0] tr,ti;
        wire [4*W-1:0] rr,ii;
        for(genvar j=0;j<4;j=j+1) begin : rotated_column
            neon_turn32 #(.W(W),.INDEX((N==16?2:-1)*j*k)) rot(
                clk,fr[j][k*W+:W],fi[j][k*W+:W],tr[j*(W+1)+:W+1],ti[j*(W+1)+:W+1]);
            assign yr[(k+j*M)*W+:W]=rr[j*W+:W],yi[(k+j*M)*W+:W]=ii[j*W+:W];
        end
        neon_radix4 #(.W(W),.IW(W+1),.INVERSE(N==16),.SHIFT(SLAST)) combine(clk,tr,ti,rr,ii);
    end
endmodule

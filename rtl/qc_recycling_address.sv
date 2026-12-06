// One address every enabled clock. Each phase returns to the same physical
// address exactly when the next check consumes its old posterior.
module neon_qc_recycling_address #(
    parameter W=10,K=1,SEL=1,ARRAY_ROM=0,
    parameter [12*K-1:0] PERIODS=1,
    parameter [84*SEL-1:0] WHICH=0,
    parameter [84*(W+1)-1:0] LIMITS=0,
    parameter [84*W-1:0] PLUS=0,WRAP=0
)(
    input wire clk,rst,advance,input wire [6:0] phase,output reg [W-1:0] address
);
    if(ARRAY_ROM==3) begin : per_phase_cursor
        // Each physical phase revisits its orbit one epoch later. Keep
        // only address metadata here. Posterior samples stay in the
        // instantiated block RAM. A reset lazily reseeds all 84 phases.
        function automatic [84*W-1:0] endpoint(input last);
            for(integer p=0;p<84;p=p+1)
                endpoint[W*p+:W]=(last ? PLUS[W*p+:W] : WRAP[W*p+:W])+LIMITS[(W+1)*p+:W+1]-last;
        endfunction
        wire [W-1:0] seed,base,last;
        neon_qc_phase_table #(.W(W),.TABLE(PLUS)) seed_address(phase,seed);
        neon_qc_phase_table #(.W(W),.TABLE(endpoint(0))) start_address(phase,base);
        neon_qc_phase_table #(.W(W),.TABLE(endpoint(1))) last_address(phase,last);
        (* ram_style="distributed" *) reg [W-1:0] cursor[0:127];
        reg first_epoch,first0,v0,v1;
        reg [6:0] p0,p1;
        reg [W-1:0] read0,seed0,current,base0,base1,last0,last1;
        always @(posedge clk) begin
            if(rst) begin first_epoch<=1;v0<=0;v1<=0;end
            else if(advance) begin
                if(phase==83) first_epoch<=0;
                v0<=1;v1<=v0;first0<=first_epoch;
                p0<=phase;p1<=p0;read0<=cursor[phase];seed0<=seed;
                current<=first0 ? seed0 : read0;
                base0<=base;base1<=base0;last0<=last;last1<=last0;
                if(v1) cursor[p1]<=current==last1 ? base1 : current+1'b1;
                address<=current;
            end
        end
    end else begin : epoch_address
    wire [K*W-1:0] epochs;
    for(genvar k=0;k<K;k=k+1) begin: orbit_length
        localparam integer N=PERIODS[12*k+:12];
        reg [W-1:0] epoch;
        always @(posedge clk) begin
            if(rst) epoch<=0;
            else if(advance && phase==83) epoch<=epoch==N-1?0:epoch+1'b1;
        end
        assign epochs[W*k+:W]=epoch;
    end
    wire [W-1:0] epoch_value,plus_value,wrap_value,range_start,range_end;
    wire [W:0] limit_value;
    if(ARRAY_ROM==2) begin : logic_table
        function automatic [84*W-1:0] endpoint(input take_end);
            for(integer p=0;p<84;p=p+1)
                endpoint[W*p+:W]=(take_end?PLUS[W*p+:W]:WRAP[W*p+:W])+LIMITS[(W+1)*p+:W+1];
        endfunction
        wire [SEL-1:0] pick;wire [W-1:0] epoch_list[0:K-1];
        for(genvar i=0;i<K;i=i+1) assign epoch_list[i]=epochs[W*i+:W];
        neon_qc_phase_table #(.W(SEL),.TABLE(WHICH)) orbit_number(phase,pick);
        neon_qc_phase_table #(.W(W+1),.TABLE(LIMITS)) phase_limit(phase,limit_value);
        neon_qc_phase_table #(.W(W),.TABLE(endpoint(0))) start_address(phase,range_start);
        neon_qc_phase_table #(.W(W),.TABLE(endpoint(1))) end_address(phase,range_end);
        assign epoch_value=epoch_list[pick];
    end else if(ARRAY_ROM==1) begin : word_addressed
        wire [SEL-1:0] orbit[0:83];
        wire [W-1:0] plus_rom[0:83],wrap_rom[0:83],epoch_list[0:K-1];
        wire [W:0] limit_rom[0:83];
        for(genvar p=0;p<84;p=p+1) begin
            assign orbit[p]=WHICH[SEL*p+:SEL];
            assign plus_rom[p]=PLUS[W*p+:W],wrap_rom[p]=WRAP[W*p+:W];
            assign limit_rom[p]=LIMITS[(W+1)*p+:W+1];
        end
        for(genvar i=0;i<K;i=i+1) assign epoch_list[i]=epochs[W*i+:W];
        assign epoch_value=epoch_list[orbit[phase]],limit_value=limit_rom[phase];
        assign plus_value=plus_rom[phase],wrap_value=wrap_rom[phase];
    end else begin : packed_addressed
        wire [SEL-1:0] pick=WHICH[SEL*phase+:SEL];
        assign epoch_value=epochs[W*pick+:W],plus_value=PLUS[W*phase+:W];
        assign wrap_value=WRAP[W*phase+:W],limit_value=LIMITS[(W+1)*phase+:W+1];
    end
    reg [W-1:0] counter0,counter1,positive,wrapped,offset;
    reg [W:0] limit;
    if(ARRAY_ROM==2) begin : orbit_offset
        reg [W-1:0] base0,end0,base1,end1,difference;
        reg borrow;
        always @(posedge clk) if(advance) begin
            counter0<=epoch_value;limit<=limit_value;base0<=range_start;end0<=range_end;
            {borrow,difference}<={1'b0,counter0}-limit;base1<=base0;end1<=end0;
            address<=difference+(borrow?end1:base1);
        end
    end else always @(posedge clk) if(advance) begin
        counter0<=epoch_value;
        positive<=plus_value;
        wrapped<=wrap_value;
        limit<=limit_value;
        counter1<=counter0;
        offset<=counter0<limit?positive:wrapped;
        address<=counter1+offset;
    end
    end
endmodule

// For a regular return, phase p always returns to p+low modulo 84.
// The gcd residue identifies a disjoint address orbit. Consecutive visits
// to one residue differ by one of a few constant increments. Signed
// redundant residues keep the modulus comparison off the feedback path.
module neon_qc_orbit_step #(
    parameter W=10,G=1,
    parameter [84*(W+1)-1:0] POS=0,NEG=0,
    parameter [84*W-1:0] BASE=0,ENDPOINT=0
)(input wire clk,rst,advance,input wire [6:0] phase,output reg [W-1:0] address);
    wire [W:0] positive,negative;
    wire [W-1:0] lower,upper;
    neon_qc_phase_table #(.W(W+1),.TABLE(POS)) positive_increment(phase,positive);
    neon_qc_phase_table #(.W(W+1),.TABLE(NEG)) negative_increment(phase,negative);
    neon_qc_phase_table #(.W(W),.TABLE(BASE)) lower_limit(phase,lower);
    neon_qc_phase_table #(.W(W),.TABLE(ENDPOINT)) upper_limit(phase,upper);
    reg [W:0] rotation[0:G-1];
    reg starting;
    wire [W:0] residue=starting ? 0 : rotation[G-1];
    wire [W:0] step=residue[W] ? positive : negative;
    always @(posedge clk) if(advance) begin
        rotation[0]<=residue+step;
        for(integer k=1;k<G;k=k+1) rotation[k]<=rotation[k-1];
    end
    reg [W-1:0] relative,bias,resolved;
    always @(posedge clk) begin
        if(rst) starting<=1;
        else if(advance) begin
            if(phase==G-1) starting<=0;
            relative<=residue[W-1:0];bias<=residue[W] ? upper : lower;
            resolved<=relative+bias;
            address<=resolved;
        end
    end
endmodule

// The high page has only 20 legal entries. Explicit LUTs keep address
// descriptors out of the BRAM blocks assigned to posterior samples.
module neon_qc_phase_table #(parameter W=1,parameter [84*W-1:0] TABLE=0)(
    input wire [6:0] phase,output wire [W-1:0] descriptor
);
    function automatic [63:0] page(input integer bit_index,input integer high_page);
        integer index_in_page,address;
        for(integer i=0;i<64;i=i+1) begin
            index_in_page=i%32;
            address=high_page?(64+(index_in_page<20?index_in_page:index_in_page%16)):i;
            page[i]=TABLE[W*address+bit_index];
        end
    endfunction
    for(genvar k=0;k<W;k=k+1) begin : plane
        localparam [63:0] LO=page(k,0),HI=page(k,1);
        wire low,high;
        if(LO==0 || &LO) assign low=LO[0];
        else LUT6 #(.INIT(LO)) lower(.I0(phase[0]),.I1(phase[1]),.I2(phase[2]),.I3(phase[3]),.I4(phase[4]),.I5(phase[5]),.O(low));
        if(HI==0 || &HI) assign high=HI[0];
        else LUT5 #(.INIT(HI[31:0])) upper(.I0(phase[0]),.I1(phase[1]),.I2(phase[2]),.I3(phase[3]),.I4(phase[4]),.O(high));
        assign descriptor[k]=phase[6]?high:low;
    end
endmodule

module neon_qc_recycling_deep(input wire clk,enable,input wire [10:0] a,b,
    input wire [17:0] next_a,next_b,output wire [17:0] prior_a,prior_b);
    wire [31:0] qa,qb;wire [3:0] pa,pb;
    assign prior_a={pa[1:0],qa[15:0]},prior_b={pb[1:0],qb[15:0]};
    RAMB36E2 #(.CLOCK_DOMAINS("COMMON"),.DOA_REG(0),.DOB_REG(0),
        .READ_WIDTH_A(18),.WRITE_WIDTH_A(18),.READ_WIDTH_B(18),.WRITE_WIDTH_B(18),
        .WRITE_MODE_A("READ_FIRST"),.WRITE_MODE_B("READ_FIRST")) ram(
        .CLKARDCLK(clk),.CLKBWRCLK(clk),.ADDRARDADDR({a,4'd0}),.ADDRBWRADDR({b,4'd0}),
        .DINADIN({16'd0,next_a[15:0]}),.DINPADINP({2'd0,next_a[17:16]}),
        .DINBDIN({16'd0,next_b[15:0]}),.DINPBDINP({2'd0,next_b[17:16]}),
        .DOUTADOUT(qa),.DOUTPADOUTP(pa),.DOUTBDOUT(qb),.DOUTPBDOUTP(pb),
        .ENARDEN(enable),.ENBWREN(enable),.WEA(4'b0011),.WEBWE(8'h03),.SLEEP(1'b0),
        .ADDRENA(1'b1),.ADDRENB(1'b1),.REGCEAREGCE(1'b1),.REGCEB(1'b1),
        .RSTRAMARSTRAM(1'b0),.RSTRAMB(1'b0),.RSTREGARSTREG(1'b0),.RSTREGB(1'b0),
        .CASDIMUXA(1'b0),.CASDIMUXB(1'b0),.CASDOMUXA(1'b0),.CASDOMUXB(1'b0),
        .CASDOMUXEN_A(1'b0),.CASDOMUXEN_B(1'b0),.CASOREGIMUXA(1'b0),.CASOREGIMUXB(1'b0),
        .CASOREGIMUXEN_A(1'b0),.CASOREGIMUXEN_B(1'b0),.CASDINA(32'd0),.CASDINB(32'd0),.CASDINPA(4'd0),.CASDINPB(4'd0),
        .INJECTDBITERR(1'b0),.INJECTSBITERR(1'b0),.CASINDBITERR(1'b0),.CASINSBITERR(1'b0));
endmodule

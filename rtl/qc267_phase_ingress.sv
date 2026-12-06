// Four stripes, fourteen banks per stripe. Each accepted input column writes
// its fourteen six-clock bundles directly into fourteen independent SDP RAMs.
module neon_qc267_phase_pack #(parameter MULT=211)(
    input wire clk,input wire [1023:0] data,input wire [7:0] rotation,
    input wire [2:0] skip,input wire [1:0] quarter,
    output wire [1007:0] bundles,output wire [15:0] helpers);
    wire [1023:0] lifted;
    neon_qc267_lift_rotate #(.MULT(MULT)) lift(clk,data,rotation,lifted);
    reg [2:0] skip_q;reg [1:0] quarter_q;
    always @(posedge clk) begin skip_q<=skip;quarter_q<=quarter;end
    for(genvar j=0;j<252;j=j+1) begin : ordinary
        localparam BASE=j+j/63;
        localparam [3:0] SECTION=(j%63)/9;
        // The 63 ordinary nibbles in a quarter fall into seven groups of nine.
        // Crossing the quarter boundary skips its one helper nibble.
        wire cross_helper={1'b0,skip_q}+SECTION>=4'd7;
        assign bundles[4*j+:4]=cross_helper ? lifted[4*(BASE+1)+:4] : lifted[4*BASE+:4];
    end
    wire [15:0] local_helpers;
    for(genvar q=0;q<4;q=q+1) begin : fourth
        wire [27:0] choices;
        for(genvar k=0;k<7;k=k+1) assign choices[4*k+:4]=lifted[4*(64*q+63-9*k)+:4];
        assign local_helpers[4*q+:4]=choices[4*skip_q+:4];
        wire [1:0] from_quarter=q-quarter_q;
        assign helpers[4*q+:4]=local_helpers[4*from_quarter+:4];
    end
endmodule

// The striped column assignment bounds every remaining lift rotation to
// 0..15. Combine its low bit with the skip of one exceptional lift.
module neon_qc267_fine_pack #(parameter MULT=211)(
    input wire clk,input wire [1023:0] data,input wire [7:0] rotation,
    input wire [2:0] skip,input wire [1:0] quarter,
    output wire [1007:0] bundles,output wire [15:0] helpers);
    wire [1023:0] fixed_lift,even_data;
    reg [1023:0] middle;
    reg plus_eight,plus_one;reg [2:0] skip_q;reg [1:0] quarter_q;
    always @(posedge clk) begin
        plus_eight<=rotation[3];plus_one<=rotation[0];skip_q<=skip;quarter_q<=quarter;
    end
    for(genvar z=0;z<256;z=z+1) begin : location
        assign fixed_lift[4*((MULT*z)%256)+:4]=data[4*z+:4];
        for(genvar b=0;b<4;b=b+1) begin : low_select
            wire portion;
            LUT6 #(.INIT(64'hff00f0f0ccccaaaa)) four(
                .I0(fixed_lift[4*z+b]),.I1(fixed_lift[4*((z+2)%256)+b]),
                .I2(fixed_lift[4*((z+4)%256)+b]),.I3(fixed_lift[4*((z+6)%256)+b]),
                .I4(rotation[1]),.I5(rotation[2]),.O(portion));
            always @(posedge clk) middle[4*z+b]<=portion;
        end
        for(genvar b=0;b<4;b=b+2) begin : high_select
            localparam A=4*z+b,B=4*((z+8)%256)+b;
            LUT6_2 #(.INIT(64'hff00f0f0ccccaaaa)) two(
                .I0(middle[A]),.I1(middle[B]),.I2(middle[A+1]),.I3(middle[B+1]),
                .I4(plus_eight),.I5(1'b1),.O5(even_data[A]),.O6(even_data[A+1]));
        end
    end
    for(genvar j=0;j<252;j=j+1) begin : ordinary
        localparam BASE=j+j/63,SECTION=(j%63)/9;
        wire crosses={1'b0,skip_q}+SECTION>=7;
        for(genvar b=0;b<4;b=b+1) begin : bit_pick
            LUT5 #(.INIT(32'hf0ccccaa)) pick(
                .I0(even_data[4*BASE+b]),.I1(even_data[4*((BASE+1)%256)+b]),
                .I2(even_data[4*((BASE+2)%256)+b]),.I3(plus_one),.I4(crosses),.O(bundles[4*j+b]));
        end
    end
    wire [15:0] local_helpers;
    for(genvar q=0;q<4;q=q+1) begin : fourth
        wire [27:0] candidates;
        for(genvar k=0;k<7;k=k+1) begin : index
            localparam Z=64*q+63-9*k;
            assign candidates[4*k+:4]=plus_one ? even_data[4*((Z+1)%256)+:4] : even_data[4*Z+:4];
        end
        assign local_helpers[4*q+:4]=candidates[4*skip_q+:4];
        wire [1:0] from_quarter=q-quarter_q;
        assign helpers[4*q+:4]=local_helpers[4*from_quarter+:4];
    end
endmodule

module neon_qc267_visit_rom #(parameter [755:0] CONTENT=0)(
    input wire [6:0] phase,output wire [8:0] value);
    wire [8:0] words[0:83];
    for(genvar p=0;p<84;p=p+1) assign words[p]=CONTENT[9*p+:9];
    assign value=words[phase];
endmodule

module neon_qc267_phase_bank #(parameter ULTRA=0,ADDR_BITS=10)(
    input wire clk,we,input wire [9:0] wa,ra,input wire [71:0] data,output wire [71:0] result);
    if(ULTRA) begin : u
        (* ram_style="ultra" *) reg [71:0] ram[0:(1<<ADDR_BITS)-1];reg [71:0] q;
        always @(posedge clk) begin if(we) ram[wa[ADDR_BITS-1:0]]<=data;q<=ram[ra[ADDR_BITS-1:0]];end
        assign result=q;
    end else begin : b
        (* ram_style="block" *) reg [71:0] ram[0:(1<<ADDR_BITS)-1];reg [71:0] q;
        always @(posedge clk) begin if(we) ram[wa[ADDR_BITS-1:0]]<=data;q<=ram[ra[ADDR_BITS-1:0]];end
        assign result=q;
    end
endmodule

module neon_qc267_phase_rotate #(parameter WIDTH=72,INVERSE=0,BANKS=14)(
    input wire [BANKS*WIDTH-1:0] data,input wire [3:0] amount,output wire [BANKS*WIDTH-1:0] rotated);
    localparam STAGES=$clog2(BANKS);
    wire [BANKS*WIDTH-1:0] step[0:STAGES];
    assign step[0]=data;
    for(genvar s=0;s<STAGES;s=s+1) for(genvar g=0;g<BANKS;g=g+1) begin
        localparam AT=(BANKS+g+(INVERSE ? (1<<s) : -(1<<s)))%BANKS;
        assign step[s+1][g*WIDTH+:WIDTH]=amount[s] ? step[s][AT*WIDTH+:WIDTH] : step[s][g*WIDTH+:WIDTH];
    end
    assign rotated=step[STAGES];
endmodule

// A 14-way rotation is two stages of four constant displacements. Each
// output bit of a stage uses all six inputs of a single physical LUT.
module neon_qc267_return_rotate #(parameter WIDTH=72)(
    input wire [14*WIDTH-1:0] data,input wire [3:0] amount,output wire [14*WIDTH-1:0] rotated);
    wire [14*WIDTH-1:0] level[0:2];
    assign level[0]=data;
    for(genvar s=0;s<2;s=s+1) begin : stage
        localparam STEP=1<<(2*s);
        for(genvar bank=0;bank<14;bank=bank+1) begin : destination
            for(genvar b=0;b<WIDTH;b=b+1) begin : bit_mux
                LUT6 #(.INIT(64'hff00f0f0ccccaaaa)) select4(
                    .I0(level[s][bank*WIDTH+b]),.I1(level[s][((bank+STEP)%14)*WIDTH+b]),
                    .I2(level[s][((bank+2*STEP)%14)*WIDTH+b]),.I3(level[s][((bank+3*STEP)%14)*WIDTH+b]),
                    .I4(amount[2*s]),.I5(amount[2*s+1]),.O(level[s+1][bank*WIDTH+b]));
            end
        end
    end
    assign rotated=level[2];
endmodule

// A bank read contains six successive 12-bit check inputs. At output
// phase p, slice j came from bank b at phase p-j. Its fixed destination
// is (6*b+j-p) modulo 84. Share the short delays across all columns.
module neon_qc267_diagonal_return(
    input wire clk,input wire [6:0] phase,input wire [1007:0] raw,output wire [1007:0] by_site);
    wire [1007:0] layer[0:3];
    reg [6:0] p1,p;
    always @(posedge clk) begin p1<=phase;p<=p1;end
    for(genvar n=0;n<84;n=n+1) begin : input_site
        localparam D=n%6+1;
        (* shreg_extract="no" *) reg [11:0] delay_line[0:D-1];
        always @(posedge clk) begin
            delay_line[0]<=raw[12*n+:12];
            for(integer i=1;i<D;i=i+1) delay_line[i]<=delay_line[i-1];
        end
        assign layer[0][12*n+:12]=delay_line[D-1];
    end
    for(genvar s=0;s<3;s=s+1) for(genvar n=0;n<84;n=n+1) begin : permute
        localparam STEP=1<<(2*s);
        for(genvar j=0;j<12;j=j+1) begin : bit_mux
            LUT6 #(.INIT(64'hff00f0f0ccccaaaa)) select4(
                .I0(layer[s][12*n+j]),.I1(layer[s][12*((n+STEP)%84)+j]),
                .I2(layer[s][12*((n+2*STEP)%84)+j]),.I3(layer[s][12*((n+3*STEP)%84)+j]),
                .I4(p[2*s]),.I5(p[2*s+1]),.O(layer[s+1][12*n+j]));
        end
    end
    for(genvar n=0;n<84;n=n+1) for(genvar j=0;j<12;j=j+2) begin : last_pair
        localparam A=12*n+j,B=12*((n+64)%84)+j;
        LUT6_2 #(.INIT(64'hff00f0f0ccccaaaa)) select2(
            .I0(layer[3][A]),.I1(layer[3][B]),.I2(layer[3][A+1]),.I3(layer[3][B+1]),
            .I4(p[6]),.I5(1'b1),.O5(by_site[A]),.O6(by_site[A+1]));
    end
endmodule

module neon_qc267_phase_column #(parameter DELAY=0,LOCAL_HELPER=1)(
    input wire clk,latch,input wire [71:0] bank,input wire [2:0] select_tick,
    input wire write_helper,input wire [3:0] write_slot,next_slot,input wire [15:0] helper_data,
    input wire [6:0] next_phase,output wire [11:0] ordinary,output reg [3:0] extra);
    reg [71:0] six_ticks;
    always @(posedge clk) if(latch) six_ticks<=bank;
    wire [11:0] serial=six_ticks[12*select_tick+:12];
    if(DELAY==0) assign ordinary=serial;
    else neon_qc267_tile_delay #(.WIDTH(12),.D(DELAY)) align(clk,serial,ordinary);
    if(LOCAL_HELPER) begin : helpers
        (* ram_style="distributed" *) reg [15:0] special[0:15];
        wire [1:0] quarter=next_phase<21 ? 0 : next_phase<42 ? 1 : next_phase<63 ? 2 : 3;
        always @(posedge clk) begin
            if(write_helper) special[write_slot]<=helper_data;
            extra<=special[next_slot][4*quarter+:4];
        end
    end else assign extra=4'd0;
endmodule

// One read returns all four exceptional lifts of a column. The synthesis
// schedule reads each column once per 84 clocks; its four consumers are
// exactly 21 clocks apart. The fixed taps are shared across the stripe.
module neon_qc267_helper_store #(parameter LAST=27,ADDR_BITS=10)(
    input wire clk,we,input wire [9:0] wr_addr,rd_addr,input wire [15:0] data,
    output wire [16*(LAST+1)-1:0] taps);
    (* ram_style="block" *) reg [15:0] memory[0:(1<<ADDR_BITS)-1];reg [15:0] q;
    always @(posedge clk) begin if(we) memory[wr_addr[ADDR_BITS-1:0]]<=data;q<=memory[rd_addr[ADDR_BITS-1:0]];end
    for(genvar k=0;k<4;k=k+1) begin : quarter
        wire [3:0] start;
        if(k==0) assign start=q[3:0];
        else neon_qc267_tile_delay #(.WIDTH(4),.D(21*k)) offset(clk,q[4*k+:4],start);
        assign taps[4*k+:4]=start;
        for(genvar j=1;j<=LAST;j=j+1) begin
            reg [3:0] t;
            always @(posedge clk) t<=taps[16*(j-1)+4*k+:4];
            assign taps[16*j+4*k+:4]=t;
        end
    end
endmodule

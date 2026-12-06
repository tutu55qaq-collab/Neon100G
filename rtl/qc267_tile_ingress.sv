// Each received pair is rotated once. The consumer's static edge order is
// thus part of the address convention of the only resident soft-value store.
module neon_qc267_lift_rotate #(parameter MULT=211)(
    input wire clk,input wire [1023:0] data,input wire [7:0] amount,
    output wire [1023:0] ordered);
    wire [1023:0] fixed_lift;
    for(genvar z=0;z<256;z=z+1) begin
        assign fixed_lift[4*((MULT*z)%256)+:4]=data[4*z+:4];
    end
    reg [7:0] select_b;reg [1023:0] middle;
    wire [2047:0] doubled={fixed_lift,fixed_lift};
    always @(posedge clk) begin
        middle<=doubled[4*amount[3:0]+:1024];select_b<=amount;
    end
    wire [2047:0] coarse={middle,middle};
    assign ordered=coarse[64*select_b[7:4]+:1024];
endmodule

// Fixed-depth delays carry data only. No reset or enable is needed, so
// the mapper can pack the long diagonals into native SRLs.
module neon_qc267_tile_delay #(parameter WIDTH=104,D=1)(
    input wire clk,input wire [WIDTH-1:0] value,output wire [WIDTH-1:0] delayed);
    (* shreg_extract="yes" *) reg [WIDTH-1:0] taps[0:D-1];
    always @(posedge clk) begin
        taps[0]<=value;
        for(integer n=1;n<D;n=n+1) taps[n]<=taps[n-1];
    end
    assign delayed=taps[D-1];
endmodule

// Transpose a tile of 32 pair arrivals by 21 groups of four check clocks.
// A stage exchanges one bit of the lane number with one bit of the tick.
// The 11 unused inputs vanish at synthesis. Each stage adds 2**s+1 clocks.
module neon_qc267_tile_ingress #(parameter MULT=211)(
    input wire clk,rst,put,input wire [6:0] pair_index,input wire [3:0] input_slot,
    input wire [2047:0] pair_data,input wire [15:0] rotations,
    output wire write_valid,output wire [3:0] write_slot,output wire [1:0] write_tile,
    output wire [4:0] write_block,output wire [64*52-1:0] columns);
    wire [21*104-1:0] packed_pair;
    for(genvar side=0;side<2;side=side+1) begin : polarization
        wire [1023:0] ordered;
        neon_qc267_lift_rotate #(.MULT(MULT)) rotate(clk,pair_data[1024*side+:1024],rotations[8*side+:8],ordered);
        for(genvar block=0;block<21;block=block+1) begin : four_ticks
            for(genvar j=0;j<4;j=j+1) begin : ordinary
                localparam PH=4*block+j, I=(PH/21)*64+(PH%21)*3;
                assign packed_pair[104*block+52*side+12*j+:12]=ordered[4*I+:12];
            end
            localparam LAST=(4*block+3)/21, FIRST=4*block/21;
            localparam EXTRA=(4*block+3)%21==20 || LAST!=FIRST;
            assign packed_pair[104*block+52*side+48+:4]=EXTRA ? ordered[4*(64*FIRST+63)+:4] : 4'd0;
        end
    end
    reg push;reg [5:0] tile_id;
    reg [5:0] wr,rd;reg [6:0] resident;
    reg [4:0] tick;reg reading;
    wire take=tick==0 ? resident>=32 : reading;
    // Admission at each tile boundary guarantees at most 63 queued pairs,
    // even when every incoming clock carries a pair.
    (* ram_style="distributed" *) reg [21*104+5:0] fifo[0:63];
    reg [21*104+5:0] sample;reg real_pair;reg [4:0] sample_tick;
    always @(posedge clk) begin
        if(rst) begin wr<=0;rd<=0;resident<=0;tick<=0;reading<=0;push<=0;real_pair<=0;end
        else begin
            push<=put;tile_id<={input_slot,pair_index[6:5]};
            if(push) begin fifo[wr]<={tile_id,packed_pair};wr<=wr+1'b1;end
            sample<=fifo[rd];sample_tick<=tick;real_pair<=take;
            if(take) rd<=rd+1'b1;
            resident<=resident+push-take;tick<=tick+1'b1;
            if(tick==0) reading<=take;
        end
    end
    wire [32*104-1:0] level[0:5];
    assign level[0]={{(11*104){1'b0}},sample[0+:21*104]};
    for(genvar s=0;s<5;s=s+1) begin : exchange
        localparam D=1<<s, PRE=D-1+s;
        wire [4:0] local_tick=sample_tick-PRE;
        for(genvar lower=0;lower<32;lower=lower+1) if((lower&D)==0) begin : cell_pair
            wire [103:0] upper_delayed;
            wire [103:0] lower_now=level[s][104*lower+:104];
            neon_qc267_tile_delay #(.D(D)) hi(clk,level[s][104*(lower+D)+:104],upper_delayed);
            reg [103:0] upper;
            always @(posedge clk) upper<=local_tick[s] ? lower_now : upper_delayed;
            wire [103:0] lower_in=local_tick[s] ? upper_delayed : lower_now;
            neon_qc267_tile_delay #(.D(D+1)) lo(clk,lower_in,level[s+1][104*lower+:104]);
            assign level[s+1][104*(lower+D)+:104]=upper;
        end
    end
    wire [11:0] descriptor;
    neon_qc267_tile_delay #(.WIDTH(12),.D(36)) control(clk,
        {real_pair,sample[21*104+:6],sample_tick},descriptor);
    assign {write_slot,write_tile,write_block}=descriptor[10:0];
    // The unreset SRL is masked until its first initialized descriptor.
    reg [5:0] warm;
    always @(posedge clk) if(rst) warm<=0;else if(warm<37) warm<=warm+1'b1;
    assign write_valid=warm==37 && descriptor[11] && write_block<21;
    assign columns=level[5];
endmodule

// Four columns share a physical SDP bank. One 52-bit word holds the twelve
// regular LLRs and the possible helper LLR for four successive check clocks.
module neon_qc267_tile_bank #(parameter ULTRA=1)(
    input wire clk,we,input wire [3:0] wr_tag,input wire [1:0] wr_tile,
    input wire [4:0] wr_block,input wire [51:0] wr_data,
    input wire [3:0] rd_tag,input wire [1:0] rd_tile,input wire [4:0] rd_block,
    output wire [51:0] result);
    wire [10:0] wa=84*wr_tag+21*wr_tile+wr_block, ra=84*rd_tag+21*rd_tile+rd_block;
    if(ULTRA) begin : u
        (* ram_style="ultra" *) reg [51:0] memory[0:1343];reg [51:0] q;
        always @(posedge clk) begin if(we) memory[wa]<=wr_data;q<=memory[ra];end
        assign result=q;
    end else begin : b
        (* ram_style="block" *) reg [51:0] memory[0:1343];reg [51:0] q;
        always @(posedge clk) begin if(we) memory[wa]<=wr_data;q<=memory[ra];end
        assign result=q;
    end
endmodule

module neon_qc267_tile_column #(parameter DELAY=0)(
    input wire clk,latch,input wire [51:0] bank,input wire [1:0] phase,
    output wire [11:0] ordinary,output wire [3:0] extra);
    reg [51:0] four_ticks;
    always @(posedge clk) if(latch) four_ticks<=bank;
    wire [1:0] early=phase+DELAY;
    wire [15:0] selected={four_ticks[51:48],four_ticks[early*12+:12]};
    if(DELAY==0) assign {extra,ordinary}=selected;
    else neon_qc267_tile_delay #(.WIDTH(16),.D(DELAY)) align(clk,selected,{extra,ordinary});
endmodule

// Eight adjacent lifts per word, with independent words packed into the same
// hard RAM data port. The controller retires six real layered passes per batch.
module neon_qc_batch_update #(parameter WORDS=33,STRIDED=0,STATE38=0)(
    input wire clk,rst,start,seed,input wire [4:0] seed_bank,seed_row,seed_grp,
    input wire [WORDS*48-1:0] seed_data,output reg busy,output wire done,
    output wire retire,output wire [4:0] wr_layer,wr_grp,output wire [2:0] wr_turn,
    output wire [WORDS*8*203-1:0] posterior,output wire [WORDS*8*40-1:0] new_state
);
    `include "rtl/qc_link_layout.svh"
    `include "rtl/qc_batch_layout.svh"
    localparam LANES=8*WORDS;
    reg [35:0] plan[0:927];reg [4:0] slots[0:927];
    initial begin $readmemh("rtl/qc_link_banks.mem",plan);$readmemh("rtl/qc_link_slots.mem",slots);end
    reg [2:0] turn;reg [4:0] layer,step;
    wire issue=busy && turn<6;
    wire [4:0] grp=(STRIDED?qc_batch_start_strided(layer):qc_batch_start(layer))+step;
    wire final_issue=turn==5 && layer==28 && step==31;
    wire end_tag;
    neon_qc_delay #(.WIDTH(14),.DEPTH(8)) tags(clk,{final_issue,turn,layer,grp},{end_tag,wr_turn,wr_layer,wr_grp});
    assign done=retire && end_tag;
    always @(posedge clk) begin
        if(rst) begin busy<=0;turn<=0;layer<=0;step<=0;end
        else if(!busy && start) begin busy<=1;turn<=0;layer<=0;step<=0;end
        else if(done) busy<=0;
        else if(issue) begin
            step<=step+1'b1;
            if(step==31) begin
                layer<=layer==28?5'd0:layer+1'b1;
                if(layer==28) turn<=turn+1'b1;
            end
        end
    end
    reg read_first,read_last,use_head,valid_q,calc_valid,first_q,clean,degree_q,full;
    always @(posedge clk) begin
        read_first<=issue && step==0;read_last<=issue && step==31;use_head<=read_last;
        valid_q<=issue && !rst;calc_valid<=valid_q && !rst;
        first_q<=turn==0;clean<=first_q;degree_q<=plan[28*32+layer][35];full<=degree_q;
    end
    wire [1391:0] bank_read[0:WORDS-1],bank_write[0:WORDS-1];
    wire [86:0] offsets;
    wire [144:0] destinations;
    for(genvar b=0;b<29;b=b+1) begin : bank
        localparam S=qc_link_slots(b),AW=$clog2(32*S);
        wire [35:0] descriptor=plan[32*b+layer],writer=plan[32*b+wr_layer];
        wire [7:0] delta=descriptor[17:10];
        wire [5:0] strided_group={1'b0,grp}+{1'b0,delta[4:0]};
        wire [4:0] read_group=STRIDED?strided_group[4:0]:grp+delta[7:3];
        wire init=!busy && seed && seed_bank==b;
        wire [4:0] owner=init?seed_row:wr_layer;
        wire [AW-1:0] ra={slots[32*b+descriptor[9:5]],read_group};
        wire [AW-1:0] wa={slots[32*b+owner],(init?seed_grp:wr_grp)};
        wire [6*LANES-1:0] next,q;
        reg [2:0] offset_q,offset;
        always @(posedge clk) begin
            offset_q<=STRIDED?delta[7:5]+strided_group[5]:delta[2:0];offset<=offset_q;
        end
        assign offsets[3*b+:3]=STRIDED?offset_q:offset;
        assign destinations[5*b+:5]=writer[4:0];
        for(genvar w=0;w<WORDS;w=w+1) begin : word
            assign bank_read[w][48*b+:48]=q[48*w+:48];
            assign next[48*w+:48]=init?seed_data[48*w+:48]:bank_write[w][48*b+:48];
        end
        neon_qc_wide_post #(.WIDTH(6*LANES),.DEPTH(32*S),.ULTRA_SLICES(WORDS==33?(STATE38?qc_batch_ultra38(b):qc_batch_ultra(b)):0))
            memory(clk,init || (retire && writer[35]),issue && descriptor[35],wa,ra,next,q);
    end
    localparam STATE_WIDTH=STATE38?38:40;
    wire [STATE_WIDTH*LANES-1:0] old_q,stored;
    reg [STATE_WIDTH*LANES-1:0] read_state;
    wire [40*LANES-1:0] old;
    always @(posedge clk) read_state<=old_q;
    if(STATE38) for(genvar j=0;j<LANES;j=j+1) begin : reduced_state
        neon_qc_state_pack pack(new_state[40*j+:40],stored[38*j+:38]);
        neon_qc_state_unpack unpack(read_state[38*j+:38],full,old[40*j+:40]);
    end else begin
        assign stored=new_state;
        assign old=read_state;
    end
    neon_qc_wide_post #(.WIDTH(STATE_WIDTH*LANES),.DEPTH(29*32),.ULTRA_SLICES(WORDS==33?(STATE38?qc_batch_ultra38(29):qc_batch_ultra(29)):0))
        messages(clk,retire,issue,{wr_layer,wr_grp},{layer,grp},stored,old_q);
    wire [WORDS-1:0] valid;
    for(genvar w=0;w<WORDS;w=w+1) begin : word_pipeline
        neon_qc_batch_word #(.STRIDED(STRIDED)) datapath(clk,rst,calc_valid,full,clean,read_first,use_head,offsets,destinations,
            bank_read[w],old[320*w+:320],bank_write[w],posterior[1624*w+:1624],new_state[320*w+:320],valid[w]);
    end
    assign retire=valid[0];
endmodule

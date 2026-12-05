// Store each updated variable at its producing layer. The next occurrence
// reads that exact address. A bipartite edge colouring gives the 28/29
// simultaneous inputs and outputs one bank each, even for degree-five variables.
module neon_qc_link_update #(parameter L=8,C=2,parameter [86:0] WIDTHS={29{3'd7}},parameter STREAM_INPUT=0,POSTERIOR_CAP=0,COMPACT=0,LOCAL_WRITES=0,PIPE_INPUT=0,SCATTER_CHANNEL=0,PREFETCH_FIRST=0,SELECTED_CARRY=0,
    parameter GB=(L==256?1:$clog2(256/L)))(
    input wire clk,rst,input wire seed,input wire [$clog2(C)-1:0] seed_ctx,input wire [4:0] seed_bank,seed_row,
    input wire [GB-1:0] seed_group,input wire [7*L-1:0] seed_data,output wire seed_ready,
    input wire issue,input wire [$clog2(C)-1:0] ctx,input wire [4:0] layer,input wire [GB-1:0] grp,
    input wire first,output wire retire,output wire [$clog2(C)-1:0] wr_ctx,output wire [4:0] wr_layer,
    output wire [GB-1:0] wr_group,output wire [203*L-1:0] updated,output wire [40*L-1:0] new_state,
    input wire load,input wire [$clog2(C)-1:0] load_ctx,input wire [6:0] pair_index,input wire [2047:0] channel_pair,
    output wire channel_occupied,channel_done,output wire [$clog2(C)-1:0] channel_ctx,
    input wire [116*L-1:0] prefetched_channel
);
    localparam G=256/L,CB=$clog2(C);
    `include "rtl/qc_link_layout.svh"
    reg [35:0] plan[0:927];
    reg [4:0] slot_plan[0:927];
    initial $readmemh("rtl/qc_link_banks.mem",plan);
    initial if(COMPACT) $readmemh("rtl/qc_link_slots.mem",slot_plan);
    wire [1855:0] scattered;
    if(SCATTER_CHANNEL && STREAM_INPUT && L==16) begin : scatter_input
        neon_qc_channel_scatter #(.C(C)) memory(clk,rst,load,load_ctx,pair_index,channel_pair,
            channel_occupied,channel_done,channel_ctx,issue && first,ctx,layer,grp,scattered);
    end else assign {channel_occupied,channel_done,channel_ctx,scattered}=0;
    reg v,clean,full;
    always @(posedge clk) begin v<=issue && !rst;clean<=first;full<=plan[28*32+layer][35];end
    neon_qc_delay #(.WIDTH(CB+5+GB),.DEPTH(7+PIPE_INPUT)) tags(clk,{ctx,layer,grp},{wr_ctx,wr_layer,wr_group});
    wire [7*L-1:0] gathered[0:28];
    wire [28:0] can_seed;
    for(genvar b=0;b<29;b=b+1) begin : banks
        localparam integer W=$unsigned(WIDTHS[3*b+:3]);
        localparam integer S=COMPACT?qc_link_slots(b):29;
        wire [35:0] rd=plan[32*b+layer],wd=plan[32*b+wr_layer];
        wire [4:0] prev=rd[9:5],source=wd[4:0];
        wire [7:0] delta=rd[17:10];
        wire [GB-1:0] base=grp+(delta/L);
        wire write_result=retire && wd[35];
        assign can_seed[b]=!write_result;
        wire init=seed && seed_bank==b && !write_result;
        wire [GB-1:0] wg=init?seed_group:wr_group;
        wire [L*W-1:0] value,aligned;
        for(genvar j=0;j<L;j=j+1) begin : to_bank
            wire [W-1:0] result;
            if(LOCAL_WRITES) begin : permitted_sources
                neon_qc_local_write #(.W(W),.MASK(qc_link_write_mask(b)))
                    mux(source,updated[203*j+:203],result);
            end else begin : general_sources
                wire [6:0] by_edge[0:28];
                for(genvar i=0;i<29;i=i+1) assign by_edge[i]=updated[203*j+7*i+:7];
                assign result=by_edge[source];
            end
            assign value[W*j+:W]=init?seed_data[7*j+:W]:result;
        end
        wire [4:0] dest=init?seed_row:wr_layer;
        wire [4:0] read_slot=COMPACT?slot_plan[32*b+prev]:prev,write_slot=COMPACT?slot_plan[32*b+dest]:dest;
        wire [$clog2(C*S)-1:0] rs=ctx*S+read_slot,ws=(init?seed_ctx:wr_ctx)*S+write_slot;
        reg parity;reg [$clog2(L)-1:0] shift;
        always @(posedge clk) begin parity<=base[0];shift<=delta;end
        if(G==1) begin : whole
            wire [W*L-1:0] q;
            neon_qc_wide_post #(.WIDTH(W*L),.DEPTH(C*S),.ULTRA_SLICES(9+(b<3)))
                store(clk,init || write_result,issue && rd[35],ws,rs,value,q);
            assign aligned={q,q}>>(W*shift);
        end else begin : grouped
          wire [L*W-1:0] q[0:1];
          for(genvar h=0;h<2;h=h+1) begin : half
            wire [GB-1:0] rg=base+(base[0]!=h);
            wire [$clog2(C*S*G/2)-1:0] ra=rs*(G/2)+(rg>>1);
            wire [$clog2(C*S*G/2)-1:0] wa=ws*(G/2)+(wg>>1);
            if(STREAM_INPUT) begin : system_ram
                neon_qc_wide_post #(.WIDTH(L*W),.DEPTH(C*S*G/2),.ULTRA_SLICES(0))
                    store(clk,(init || write_result) && wg[0]==h,issue && rd[35],wa,ra,value,q[h]);
            end else begin : tile_ram
                (* ram_style="block" *) reg [L*W-1:0] mem[0:C*S*G/2-1];reg [L*W-1:0] read_q;
                always @(posedge clk) begin
                    if((init || write_result) && wg[0]==h) mem[wa]<=value;
                    if(issue && rd[35]) read_q<=mem[ra];
                end
                assign q[h]=read_q;
            end
          end
          wire [2*L*W-1:0] adjacent=parity?{q[0],q[1]}:{q[1],q[0]};
          assign aligned=adjacent>>(W*shift);
        end
        wire [4*L-1:0] received;
        reg from_channel;
        always @(posedge clk) from_channel<=STREAM_INPUT && first && rd[34];
        if(PREFETCH_FIRST && STREAM_INPUT && L==256) begin
            assign received=prefetched_channel[1024*b+:1024];
        end else if(SCATTER_CHANNEL && STREAM_INPUT && L==16) begin
            assign received=scattered[64*b+:64];
        end else if(STREAM_INPUT) begin : channel_input
            neon_qc_link_channel #(.B(b),.L(L),.C(C),.GB(GB)) channel(clk,load,load_ctx,pair_index,channel_pair,
                issue && first && rd[34],ctx,rd[33:26],rd[25:18],grp,received);
        end else assign received=0;
        for(genvar j=0;j<L;j=j+1) begin : operands
            wire [3:0] ch=received[4*j+:4];
            assign gathered[b][7*j+:7]=from_channel?{{3{ch[3]}},ch}:{{(7-W){aligned[W*j+W-1]}},aligned[W*j+:W]};
        end
    end
    assign seed_ready=!rst && (seed_bank<29) && can_seed[seed_bank];
    wire [40*L-1:0] old;
    if(STREAM_INPUT) begin : system_messages
        localparam A=$clog2(C*29*G);
        wire [A-1:0] ra=(ctx*29+layer)*G+grp,wa=(wr_ctx*29+wr_layer)*G+wr_group;
        neon_qc_wide_post #(.WIDTH(40*L),.DEPTH(C*29*G),.ULTRA_SLICES(0))
            store(clk,retire,issue,wa,ra,new_state,old);
    end else begin : tile_messages
        (* ram_style="ultra" *) reg [40*L-1:0] messages[0:C*29*G-1];reg [40*L-1:0] q;
        always @(posedge clk) begin
            if(issue) q<=messages[(ctx*29+layer)*G+grp];
            if(retire) messages[(wr_ctx*29+wr_layer)*G+wr_group]<=new_state;
        end
        assign old=q;
    end
    wire [L-1:0] valid;
    wire cv,cf,cc;
    if(PIPE_INPUT) begin : delayed_controls
        reg data_valid,degree_29,first_pass;
        always @(posedge clk) begin data_valid<=v && !rst;degree_29<=full;first_pass<=clean;end
        assign {cv,cf,cc}={data_valid,degree_29,first_pass};
    end else assign {cv,cf,cc}={v,full,clean};
    for(genvar j=0;j<L;j=j+1) begin : lift
        wire [202:0] in_post,check_post;
        wire [39:0] check_old;
        for(genvar e=0;e<29;e=e+1) assign in_post[7*e+:7]=gathered[e][7*j+:7];
        if(PIPE_INPUT) begin : bank_output_register
            reg [202:0] values;reg [39:0] messages;
            always @(posedge clk) begin values<=in_post;messages<=old[40*j+:40];end
            assign check_post=values;assign check_old=messages;
        end else begin assign check_post=in_post;assign check_old=old[40*j+:40];end
        neon_qc_min_sum_lane #(.POSTERIOR_CAP(POSTERIOR_CAP),.CAP_EDGES(29'h00000fff),.EXPLICIT_CARRY(SELECTED_CARRY?3:0)) calc(clk,rst,cv,cf,check_post,cc?40'd0:check_old,valid[j],
                                  updated[203*j+:203],new_state[40*j+:40]);
    end
    assign retire=valid[0];
endmodule

// A coloured bank can only receive these specific physical edge results.
// Make that restriction explicit before synthesis of the write data path.
module neon_qc_local_write #(parameter W=6,parameter [28:0] MASK=1)(
    input wire [4:0] source,input wire [202:0] values,output wire [W-1:0] data
);
    if((MASK & (MASK-1))==0) begin : direct
        assign data=values[7*$clog2(MASK)+:W];
    end else for(genvar k=0;k<W;k=k+1) begin : bit_select
        wire [28:0] terms;
        for(genvar e=0;e<29;e=e+1) begin : permitted
            if(MASK[e]) assign terms[e]=source==e && values[7*e+k];
            else assign terms[e]=0;
        end
        assign data[k]=|terms;
    end
endmodule

// The raw channel is consumed on the first occurrence of a natural column.
// Each arriving pair has one column of each parity, so each input bank gets
// at most one write even when both columns feed the same check operand bank.
module neon_qc_link_channel #(parameter B=0,L=16,C=4,GB=4)(
    input wire clk,load,input wire [$clog2(C)-1:0] load_ctx,input wire [6:0] pair_index,input wire [2047:0] channel_pair,
    input wire read_channel,input wire [$clog2(C)-1:0] ctx,input wire [7:0] column,shift,input wire [GB-1:0] grp,
    output wire [4*L-1:0] samples
);
    `include "rtl/qc_link_layout.svh"
    wire [1023:0] row[0:1];reg which;reg [7:0] offset;
    always @(posedge clk) begin which<=column[0];offset<=grp*L+shift;end
    for(genvar p=0;p<2;p=p+1) begin : parity
        localparam S=qc_link_load_count(2*B+p);
        if(S!=0) begin : active
            wire [7:0] writer={pair_index,p[0]};
            wire [$clog2(C*S)-1:0] wa=load_ctx*S+qc_link_load_slot(writer),ra=ctx*S+qc_link_load_slot(column);
            (* ram_style="block" *) reg [1023:0] data[0:C*S-1];reg [1023:0] q;
            always @(posedge clk) begin
                if(load && qc_link_first_bank(writer)==B) data[wa]<=channel_pair[1024*p+:1024];
                if(read_channel && column[0]==p) q<=data[ra];
            end
            assign row[p]=q;
        end else assign row[p]=0;
    end
    wire [1023:0] selected=which?row[1]:row[0];
    assign samples={selected,selected}>>(4*offset);
endmodule

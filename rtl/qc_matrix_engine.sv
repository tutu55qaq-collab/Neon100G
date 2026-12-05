// A context issues one complete layer in 256/L consecutive beats. A context
// becomes eligible for its next layer only after the previous write retires.
module neon_qc_matrix_engine #(parameter L=256,C=32,OUTER_EARLY=0,LINK_BANKS=0,POSTERIOR_CAP=0,COMPACT=0,OLDEST_READY=0,SCATTER_CHANNEL=0,FOLD_HARD=0,PREFETCH_FIRST=0,SELECTED_CARRY=0)(
    input wire clk,rst,adaptive,input wire load,input wire [$clog2(C)-1:0] load_ctx,
    input wire [6:0] pair_index,input wire [2047:0] channel_pair,output wire vacant,
    input wire [$clog2(C)-1:0] emit_ctx,input wire [5:0] constituent,
    input wire release_word,output wire done,output wire [2:0] emitted_passes,output wire [1022:0] hard,
    input wire selected_for_output,output reg [15:0] pending_work
);
    `include "rtl/qc_matrix_geometry.svh"
    `include "rtl/qc_link_layout.svh"
    localparam G=256/L,CW=$clog2(C);
    localparam FREE=0,INPUT_WORD=1,READY=2,ISSUED=3,TEST=4,OUTPUT_WORD=5,OUTER_TEST=6;
    reg [2:0] state[0:C-1],passes[0:C-1];
    reg [4:0] next_layer[0:C-1];
    reg [CW-1:0] cursor,burst_ctx;
    reg [3:0] grp;
    wire [CW-1:0] chosen;
    reg [CW-1:0] candidate,verify_ctx,probe_candidate;
    reg available,verify,probe_pending;
    wire [CW-1:0] priority_base=OLDEST_READY?emit_ctx:cursor;
    wire buffered_layer,raw_loaded;
    wire [CW-1:0] buffered_ctx,raw_loaded_ctx;
    wire [4:0] buffered_row;
    wire [29695:0] prefetched_channel;
    wire [C-1:0] can_issue;
    for(genvar k=0;k<C;k=k+1) begin : issue_status
        assign can_issue[k]=state[k]==READY && (!PREFETCH_FIRST || passes[k]!=0 ||
            (buffered_layer && buffered_ctx==k && buffered_row==next_layer[k]));
    end
    always @* begin
        candidate=cursor;available=0;verify_ctx=0;verify=0;probe_candidate=0;probe_pending=0;
        for(integer i=C-1;i>=0;i=i-1) begin
            if(can_issue[(priority_base+i)%C]) begin candidate=(priority_base+i)%C;available=1;end
            if(state[i]==TEST) begin verify_ctx=i;verify=1;end
            if(OUTER_EARLY && state[i]==OUTER_TEST) begin probe_candidate=i;probe_pending=1;end
        end
        if(PREFETCH_FIRST==2 && buffered_layer && can_issue[buffered_ctx]) begin
            candidate=buffered_ctx;available=1;
        end
    end
    assign chosen=grp!=0?burst_ctx:candidate;
    wire issue=!rst && (grp!=0 || available);
    wire [4:0] layer=next_layer[chosen];
    wire first=passes[chosen]==0;
    if(PREFETCH_FIRST && L==256) begin : first_pass_input
        reg request;
        reg [CW-1:0] request_ctx;
        reg [4:0] request_layer;
        wire consume=issue && first;
        always @* begin
            request=0;request_ctx=0;request_layer=0;
            // Start the next layer's RAM reads during check arithmetic.
            // A waiting ready context takes precedence over speculation.
            for(integer i=C-1;i>=0;i=i-1) begin
                if(passes[(cursor+i)%C]==0 && next_layer[(cursor+i)%C]<28 &&
                      (state[(cursor+i)%C]==ISSUED || (consume && chosen==(cursor+i)%C))) begin
                    request=1;request_ctx=(cursor+i)%C;request_layer=next_layer[(cursor+i)%C]+1'b1;
                end
            end
            for(integer i=C-1;i>=0;i=i-1) begin
                if(passes[(cursor+i)%C]==0 && state[(cursor+i)%C]==READY &&
                      !(buffered_layer && buffered_ctx==(cursor+i)%C && buffered_row==next_layer[(cursor+i)%C])) begin
                    request=1;request_ctx=(cursor+i)%C;request_layer=next_layer[(cursor+i)%C];
                end
            end
        end
        neon_qc_channel_prefetch #(.C(C),.EARLY_ISSUE(PREFETCH_FIRST==2)) channel(clk,rst,load,load_ctx,pair_index,channel_pair,raw_loaded,raw_loaded_ctx,
            request,request_ctx,request_layer,,,buffered_ctx,buffered_row,consume,prefetched_channel,buffered_layer);
    end else assign {buffered_layer,buffered_ctx,buffered_row,raw_loaded,raw_loaded_ctx,prefetched_channel}=0;
    wire channel_occupied,channel_done;wire [CW-1:0] channel_ctx;
    assign vacant=state[load_ctx]==FREE && !channel_occupied;
    wire snapshot_valid;wire [CW-1:0] snapshot_ctx;wire [2:0] snapshot_pass;
    wire needs_output=selected_for_output && state[emit_ctx]==OUTPUT_WORD;
    wire [65535:0] verify_bits,emit_bits;
    wire decision_valid;wire [CW-1:0] decision_ctx;wire [2:0] decision_pass;
    wire emit_cached=decision_valid && decision_ctx==emit_ctx && decision_pass==passes[emit_ctx];
    assign done=state[emit_ctx]==OUTPUT_WORD && (!FOLD_HARD || emit_cached);
    assign emitted_passes=passes[emit_ctx];
    reg probe_busy,probe_draining,probe_bad;
    reg [CW-1:0] probe_ctx;reg [5:0] probe_group;
    wire probe_cached=decision_valid && decision_ctx==probe_ctx && decision_pass==passes[probe_ctx];
    wire probe_read=OUTER_EARLY && probe_busy && !probe_draining && !needs_output && (!FOLD_HARD || probe_cached);
    wire [CW-1:0] hard_read_ctx=probe_read?probe_ctx:emit_ctx;
    wire [5:0] hard_read_group=probe_read?probe_group:constituent;
    wire checked,checked_last,nonzero;
    wire want_emit=needs_output && (FOLD_HARD!=3 || !emit_cached);
    wire want_probe=probe_busy && !probe_draining && (FOLD_HARD!=3 || (!needs_output && !probe_cached));
    wire [CW-1:0] wanted=want_emit?emit_ctx:want_probe?probe_ctx:verify_ctx;
    wire request_snapshot=want_emit || want_probe || verify;
    wire retire;
    wire [CW-1:0] wr_ctx;
    if(FOLD_HARD==3) begin : held_output
        // The BCH port holds a single codeword for 57 transfers. Keep a
        // copy for that port while the RAM scanner verifies other contexts.
        reg held_valid;reg [CW-1:0] held_ctx;reg [2:0] held_pass;
        reg [65535:0] held_bits;
        wire capture=(want_emit || want_probe) && snapshot_valid && snapshot_ctx==wanted && snapshot_pass==passes[wanted];
        always @(posedge clk) begin
            if(rst) begin held_valid<=0;held_ctx<=0;held_pass<=0;end
            else if(capture) begin held_valid<=1;held_ctx<=wanted;held_pass<=snapshot_pass;end
            else if((retire && wr_ctx==held_ctx) || (release_word && emit_ctx==held_ctx)) held_valid<=0;
            if(capture) held_bits<=verify_bits;
        end
        assign {decision_valid,decision_ctx,decision_pass}={held_valid,held_ctx,held_pass};
        assign emit_bits=held_bits;
    end else begin : shared_output
        assign {decision_valid,decision_ctx,decision_pass}={snapshot_valid,snapshot_ctx,snapshot_pass};
        if(FOLD_HARD) assign emit_bits=verify_bits;
    end
    wire [L*203-1:0] results;
    wire [L*40-1:0] new_messages;
    wire [4:0] wr_layer;wire [3:0] wr_group;
    if(LINK_BANKS) begin : forwarded
      localparam GB=G==1?1:$clog2(G);
      wire [GB-1:0] returned_group;
      assign wr_group=returned_group;
      localparam [86:0] WIDTHS=POSTERIOR_CAP==31?{29{3'd6}}:QC_LINK_WIDTHS;
      neon_qc_link_update #(.L(L),.C(C),.WIDTHS(WIDTHS),.STREAM_INPUT(1),.POSTERIOR_CAP(POSTERIOR_CAP),.COMPACT(COMPACT),.SCATTER_CHANNEL(SCATTER_CHANNEL),.PREFETCH_FIRST(PREFETCH_FIRST),.SELECTED_CARRY(SELECTED_CARRY)) updates(
        .clk(clk),.rst(rst),.seed(1'b0),.seed_ctx({CW{1'b0}}),.seed_bank(5'd0),.seed_row(5'd0),
        .seed_group({GB{1'b0}}),.seed_data({(7*L){1'b0}}),.seed_ready(),
        .issue(issue),.ctx(chosen),.layer(layer),.grp(grp[GB-1:0]),.first(first),.retire(retire),
        .wr_ctx(wr_ctx),.wr_layer(wr_layer),.wr_group(returned_group),.updated(results),.new_state(new_messages),
        .load(load),.load_ctx(load_ctx),.pair_index(pair_index),.channel_pair(channel_pair),
        .channel_occupied(channel_occupied),.channel_done(channel_done),.channel_ctx(channel_ctx),
        .prefetched_channel(prefetched_channel[116*L-1:0]));
    end else begin : column_storage
    assign {channel_occupied,channel_done,channel_ctx}=0;
    wire [L-1:0] valids;
    assign retire=valids[0];
    neon_qc_delay #(.WIDTH(CW+9),.DEPTH(7)) tags(clk,{chosen,layer,grp},{wr_ctx,wr_layer,wr_group});
    wire [7*L-1:0] bank_data[0:35];
    for(genvar b=0;b<36;b=b+1) begin : columns
        neon_qc_matrix_bank #(.B(b),.L(L),.C(C)) bank(clk,load,load_ctx,pair_index,channel_pair,
            issue,chosen,layer,grp,first,retire,wr_ctx,wr_layer,wr_group,results,bank_data[b]);
    end
    // One 40-bit sign/two-minimum state per lifted check and word context.
    (* ram_style="block" *) reg [40*L-1:0] messages[0:C*29*G-1];
    reg [40*L-1:0] old;
    reg rv,clean,full;
    reg [4:0] layer_q;
    always @(posedge clk) begin
        if(issue) old<=messages[(chosen*29+layer)*G+grp];
        if(retire) messages[(wr_ctx*29+wr_layer)*G+wr_group]<=new_messages;
        rv<=issue;clean<=first;layer_q<=layer;full<=qc_check_degree(layer)==29;
    end
    wire [L*7-1:0] edge_data[0:28];
    for(genvar e=0;e<29;e=e+1) begin : gather
        reg [5:0] bank_num[0:31];
        initial for(integer r=0;r<32;r=r+1) bank_num[r]=qc_color(qc_check_column(r,e));
        assign edge_data[e]=bank_data[bank_num[layer_q]];
    end
    for(genvar z=0;z<L;z=z+1) begin : lifted
        wire [202:0] inputs;
        for(genvar e=0;e<29;e=e+1) assign inputs[7*e+:7]=edge_data[e][7*z+:7];
        neon_qc_min_sum_lane unit(clk,rst,rv,full,inputs,clean?40'd0:old[40*z+:40],
                valids[z],results[203*z+:203],new_messages[40*z+:40]);
    end
    end

    // Each column's final occurrence latches its natural-order hard
    // decisions. A later layer cannot change those bits in the same pass.
    wire snapshot_bad;
    if(FOLD_HARD) begin : local_decisions
        if(L==256) begin : wide_snapshot
            neon_qc_hard_snapshot256 #(.C(C)) snapshot(clk,rst,retire,wr_ctx,wr_layer,results,
                request_snapshot,wanted,passes[wanted],snapshot_valid,snapshot_ctx,snapshot_pass,verify_bits);
            assign snapshot_bad=0;
        end else begin : narrow_snapshot
            neon_qc_hard_snapshot16 #(.C(C),.SCAN_SYNDROME(FOLD_HARD==2)) snapshot(clk,rst,retire,wr_ctx,wr_layer,wr_group,results,
                request_snapshot,wanted,passes[wanted],snapshot_valid,snapshot_ctx,snapshot_pass,verify_bits,snapshot_bad);
        end
    end else begin : parallel_decisions
    assign {snapshot_valid,snapshot_ctx,snapshot_pass,snapshot_bad}=0;
    for(genvar c=0;c<256;c=c+1) begin : last_decisions
        localparam R=qc_last_row(c),E=LINK_BANKS?qc_link_last_bank(c):qc_last_edge(c),SHIFT=qc_last_shift(c);
        wire [255:0] check_verify,check_emit;
        wire [L-1:0] updated_signs;
        for(genvar z=0;z<L;z=z+1) assign updated_signs[z]=results[203*z+7*E+6];
        for(genvar g=0;g<G;g=g+1) begin : sign_group
            (* ram_style="distributed" *) reg [L-1:0] signs[0:C-1];
            always @(posedge clk) if(retire && wr_layer==R && wr_group==g)
                signs[wr_ctx]<=updated_signs;
            assign check_verify[g*L+:L]=signs[verify_ctx],check_emit[g*L+:L]=signs[hard_read_ctx];
        end
        assign verify_bits[256*c+:256]={check_verify,check_verify}>>(256-SHIFT);
        assign emit_bits[256*c+:256]={check_emit,check_emit}>>(256-SHIFT);
    end
    end
    wire [CW-1:0] verdict_ctx=FOLD_HARD?snapshot_ctx:verify_ctx;
    wire verdict=FOLD_HARD?(snapshot_valid && state[snapshot_ctx]==TEST && snapshot_pass==passes[snapshot_ctx]):verify;
    wire [28:0] bad_rows;
    if(FOLD_HARD==2) assign bad_rows={28'd0,snapshot_bad};
    else for(genvar r=0;r<29;r=r+1) begin : parity_row
        localparam D=qc_check_degree(r);
        wire [255:0] partial[0:D];
        assign partial[0]=0;
        for(genvar e=0;e<D;e=e+1) begin : term
            localparam COL=qc_check_column(r,e),S=qc_check_shift(r,e);
            wire [255:0] raw=verify_bits[256*COL+:256];
            wire [255:0] rotated={raw,raw}>>S;
            assign partial[e+1]=partial[e]^rotated;
        end
        assign bad_rows[r]=|partial[D];
    end
    wire [58111:0] outer_bits;
    for(genvar k=0;k<58112;k=k+1) assign outer_bits[k]=emit_bits[(257*k)%58112];
    wire [58310:0] padded={199'd0,outer_bits};
    // Selecting one complete BCH constituent also handles the shortened tail.
    wire [1022:0] portions[0:56];
    for(genvar part=0;part<57;part=part+1) assign portions[part]=padded[1023*part+:1023];
    assign hard=portions[hard_read_group];
    if(OUTER_EARLY) begin
        neon_qc_outer_probe probe(clk,rst,probe_read,probe_group==56,hard,checked,checked_last,nonzero);
    end else begin assign {checked,checked_last,nonzero}=3'b000;end

    // Count remaining lifted groups at a nominal six passes. Only an actual
    // receiver verdict can cancel work or authorize an additional pass.
    wire early=verdict && !(|bad_rows) && passes[verdict_ctx]<6;
    wire add_pass=(verdict && (|bad_rows) && passes[verdict_ctx]==6 && !OUTER_EARLY) ||
                  (checked && checked_last && (probe_bad || nonzero));
    // All seven savings are compile-time constants. Selecting the count
    // avoids a DSP multiplier in the dispatch work counter.
    reg [15:0] cancelled_groups;
    always @* begin
        case(passes[verdict_ctx])
            0: cancelled_groups=174*G;
            1: cancelled_groups=145*G;
            2: cancelled_groups=116*G;
            3: cancelled_groups=87*G;
            4: cancelled_groups=58*G;
            5: cancelled_groups=29*G;
            default: cancelled_groups=0;
        endcase
    end
    always @(posedge clk) begin
        if(rst) pending_work<=0;
        else pending_work<=pending_work+(load && pair_index==127?6*29*G:0)
                        +(add_pass?29*G:0)-(early?cancelled_groups:16'd0)-issue;
    end

    always @(posedge clk) begin
        if(rst) begin
            for(integer k=0;k<C;k=k+1) begin state[k]<=FREE;passes[k]<=0;next_layer[k]<=0;end
            cursor<=0;grp<=0;burst_ctx<=0;probe_busy<=0;probe_draining<=0;probe_bad<=0;probe_group<=0;probe_ctx<=0;
        end else begin
            if(load) begin
                state[load_ctx]<=pair_index==127 && !SCATTER_CHANNEL && !PREFETCH_FIRST?READY:INPUT_WORD;
                passes[load_ctx]<=0;next_layer[load_ctx]<=0;
            end
            if(channel_done) state[channel_ctx]<=READY;
            if(raw_loaded) state[raw_loaded_ctx]<=READY;
            if(issue) begin
                if(grp==0) begin state[chosen]<=ISSUED;burst_ctx<=chosen;cursor<=chosen+1'b1;end
                grp<=grp==G-1?4'd0:grp+1'b1;
            end
            if(retire && wr_group==G-1) begin
                if(wr_layer==28) begin
                    passes[wr_ctx]<=passes[wr_ctx]+1'b1;next_layer[wr_ctx]<=0;
                    if(passes[wr_ctx]==(adaptive?6:5)) state[wr_ctx]<=OUTPUT_WORD;
                    else state[wr_ctx]<=adaptive?TEST:READY;
                end else begin next_layer[wr_ctx]<=wr_layer+1'b1;state[wr_ctx]<=READY;end
            end
            if(verdict) begin
                if(!(|bad_rows)) state[verdict_ctx]<=OUTPUT_WORD;
                else state[verdict_ctx]<=OUTER_EARLY && passes[verdict_ctx]==6?OUTER_TEST:READY;
            end
            if(!probe_busy && probe_pending) begin
                probe_busy<=1;probe_ctx<=probe_candidate;probe_bad<=0;probe_group<=0;probe_draining<=0;
            end
            if(probe_read) begin
                if(probe_group==56) probe_draining<=1;
                else probe_group<=probe_group+1'b1;
            end
            if(checked) begin
                probe_bad<=probe_bad || nonzero;
                if(checked_last) begin
                    state[probe_ctx]<=probe_bad || nonzero?READY:OUTPUT_WORD;
                    probe_busy<=0;
                end
            end
            if(release_word) state[emit_ctx]<=FREE;
        end
    end
endmodule

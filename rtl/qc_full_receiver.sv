// The 256-check engine and the 16-check engine decode independent whole
// words. A fixed 16:1 issue order is also the commit order at the BCH port.
module neon_qc_full_receiver #(parameter OUTER_EARLY=0,HELPER_PHASE=0,LINK_BANKS=0,POSTERIOR_CAP=0,COMPACT=0,
    HELPER_PERIOD=17,OLDEST_HELPER=0,BALANCE_WORK=0,SCATTER_HELPER=0,FOLD_HELPER=0,FOLD_MAIN=0,MAIN_QUEUE=0,PREFETCH_MAIN=0)(
    input wire clk,rst,adaptive,input wire [63:0] sequence_base,
    input wire in_valid,input wire [4:0] in_chunks,input wire [1791:0] llrs,output wire in_ready,
    output wire out_valid,input wire out_ready,output wire [511:0] payload,output wire [63:0] keep,
    output wire out_last,decision,crc_ok,seq_ok,fec_ok
);
    wire fv,fr;wire [4:0] chunks;wire [1663:0] response;
    neon_llr_rate_fifo #(.PIPE_BANKS(1)) front(clk,rst,in_valid,in_chunks,llrs,in_ready,fr,fv,chunks,response);
    localparam MAIN_C=COMPACT?16:32;
    reg [4:0] load_schedule,emit_schedule;
    reg [$clog2(MAIN_C)-1:0] main_load,main_emit;
    reg [1:0] aux_load,aux_emit;
    reg [6:0] pair_index;reg [5:0] constituent;
    // Start the high-latency engine first. Subsequent short-latency words
    // can finish while that oldest word is in flight.
    wire main_free,aux_free,main_done,aux_done;
    wire [15:0] main_work,aux_work;
    wire put,released,load_aux,emit_aux,has_owner;
    if(BALANCE_WORK) begin : dispatch
        // A 1024-group commit queue adds at most 19 owners, including
        // the two partially transferred words, to the 36 engine contexts.
        reg owners[0:63];reg [5:0] tail,head;reg first_word,selected;
        wire estimated_earlier={1'b0,main_work}>={1'b0,aux_work}+17'd2610;
        wire dynamic_mode=BALANCE_WORK==1 || adaptive;
        // Forced six has constant work per word and uses its measured fixed
        // service interval. Adaptive mode follows the work actually retired.
        wire choice=dynamic_mode?(aux_free && (first_word || !main_free || estimated_earlier)):(load_schedule==HELPER_PHASE);
        assign load_aux=pair_index==0?choice:selected;
        assign has_owner=head!=tail;
        assign emit_aux=has_owner && owners[head];
        always @(posedge clk) begin
            if(rst) begin tail<=0;head<=0;selected<=0;first_word<=1;end
            else begin
                if(put && pair_index==0) begin
                    selected<=choice;owners[tail]<=choice;tail<=tail+1'b1;first_word<=0;
                end
                if(released) head<=head+1'b1;
            end
        end
    end else begin : fixed_dispatch
        assign load_aux=load_schedule==HELPER_PHASE,emit_aux=emit_schedule==HELPER_PHASE,has_owner=1'b1;
    end
    wire pair_valid;
    wire pair_ready=pair_index!=0 || (load_aux?aux_free:main_free);
    assign put=pair_valid && pair_ready;
    wire [2047:0] channel_pair;
    neon_qc_pair_buffer pair_buffer(clk,rst,fv,chunks,response,fr,pair_valid,pair_ready,channel_pair);
    wire [1022:0] main_hard,aux_hard;
    wire [2:0] main_passes,aux_passes;
    wire [2:0] emitted_passes=emit_aux?aux_passes:main_passes;
    wire word_done=has_owner && (emit_aux?aux_done:main_done);
    wire outer_ready;
    wire outer_fire=word_done && outer_ready;
    assign released=outer_fire && constituent==56;
    wire raw_done,main_release,main_selected;
    wire [5:0] main_constituent;
    wire [2:0] raw_passes;
    wire [1022:0] raw_hard;
    if(MAIN_QUEUE) begin : completed_main
        // Free a completed main context even while an earlier helper word
        // is still iterating. Only ordered groups are taken by the BCH port.
        reg [5:0] group_number;
        wire store=raw_done && main_selected;
        assign main_constituent=group_number;
        assign main_release=store && group_number==56;
        always @(posedge clk) begin
            if(rst) group_number<=0;
            else if(store) group_number<=main_release?0:group_number+1'b1;
        end
        neon_qc_commit_fifo queue(clk,rst,raw_done,main_selected,{raw_passes,raw_hard},
            main_done,has_owner && !emit_aux && outer_ready,{main_passes,main_hard});
    end else begin : direct_main
        assign main_constituent=constituent;
        assign main_release=released && !emit_aux;
        assign main_selected=!emit_aux;
        assign {main_done,main_passes,main_hard}={raw_done,raw_passes,raw_hard};
    end
    neon_qc_matrix_engine #(.L(256),.C(MAIN_C),.OUTER_EARLY(OUTER_EARLY),.LINK_BANKS(LINK_BANKS),.POSTERIOR_CAP(POSTERIOR_CAP),.COMPACT(COMPACT),.FOLD_HARD(FOLD_MAIN),.PREFETCH_FIRST(PREFETCH_MAIN),.SELECTED_CARRY(PREFETCH_MAIN==2)) wide(clk,rst,adaptive,put && !load_aux,main_load,
        pair_index,channel_pair,main_free,main_emit,main_constituent,main_release,raw_done,raw_passes,raw_hard,main_selected,main_work);
    neon_qc_matrix_engine #(.L(16),.C(4),.OUTER_EARLY(OUTER_EARLY),.LINK_BANKS(LINK_BANKS),.POSTERIOR_CAP(POSTERIOR_CAP),.COMPACT(COMPACT),.OLDEST_READY(OLDEST_HELPER),.SCATTER_CHANNEL(SCATTER_HELPER),.FOLD_HARD(FOLD_HELPER),.SELECTED_CARRY(PREFETCH_MAIN==2)) narrow(clk,rst,adaptive,put && load_aux,aux_load,
        pair_index,channel_pair,aux_free,aux_emit,constituent,released && emit_aux,aux_done,aux_passes,aux_hard,emit_aux,aux_work);
    neon_qc_parallel_payload #(.LOCAL_SHORT(1)) back(clk,rst,sequence_base,word_done,emit_aux?aux_hard:main_hard,
        outer_ready,out_valid,out_ready,payload,keep,out_last,decision,crc_ok,seq_ok,fec_ok);
    always @(posedge clk) begin
        if(rst) begin
            load_schedule<=0;emit_schedule<=0;main_load<=0;main_emit<=0;
            aux_load<=0;aux_emit<=0;pair_index<=0;constituent<=0;
        end else begin
            if(put) begin
                pair_index<=pair_index+1'b1;
                if(pair_index==127) begin
                    load_schedule<=load_schedule==HELPER_PERIOD-1?0:load_schedule+1'b1;
                    if(load_aux) aux_load<=aux_load+1'b1;else main_load<=main_load+1'b1;
                end
            end
            if(outer_fire) begin
                constituent<=released?0:constituent+1'b1;
                if(released) begin
                    emit_schedule<=emit_schedule==HELPER_PERIOD-1?0:emit_schedule+1'b1;
                    if(emit_aux) aux_emit<=aux_emit+1'b1;
                end
            end
            if(main_release) main_emit<=main_emit+1'b1;
        end
    end
endmodule

module neon_qc_commit_fifo #(parameter AW=10)(
    input wire clk,rst,input wire in_valid,output wire in_ready,input wire [1025:0] in_group,
    output reg out_valid,input wire out_ready,output wire [1025:0] out_group
);
    localparam DEPTH=1<<AW;
    reg [AW-1:0] write_addr,read_addr;reg [AW:0] stored;
    wire fetch=(!out_valid || out_ready) && stored!=0;
    // At full occupancy the read and write pointers alias. Leave one
    // clock before accepting into that address, independent of RAM mode.
    assign in_ready=!rst && stored<DEPTH;
    wire push=in_valid && in_ready;
    (* ram_style="block" *) reg [1025:0] memory[0:DEPTH-1];reg [1025:0] read_value;
    always @(posedge clk) begin
        if(push) memory[write_addr]<=in_group;
        if(fetch) read_value<=memory[read_addr];
        if(rst) begin write_addr<=0;read_addr<=0;stored<=0;out_valid<=0;end
        else begin
            if(push) write_addr<=write_addr+1'b1;
            if(fetch) read_addr<=read_addr+1'b1;
            stored<=stored+push-fetch;
            if(!out_valid || out_ready) out_valid<=fetch;
        end
    end
    assign out_group=read_value;
endmodule

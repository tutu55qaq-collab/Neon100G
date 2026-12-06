// Production boundary shared by the full-superframe tests and physical build.
// All scheduling inputs originate from received data or local storage credits.
module neon_qc267_receiver #(parameter GROUPS=12, INPUT_SLOTS=16, LEAD=84)(
    input wire clk,rst,adaptive,input wire [63:0] sequence_base,input wire in_valid,
    input wire [4:0] in_chunks,input wire [1791:0] llrs,output wire in_ready,
    output wire out_valid,input wire out_ready,output wire [511:0] payload,output wire [63:0] keep,
    output wire out_last,decision,crc_ok,seq_ok,fec_ok,fault);
    wire warm;wire core_reset=rst || !warm;
    wire [266:0] issue,load_first,updated_valid;wire [46457:0] channel,updated;
    neon_qc_recycling_inner core(clk,rst,issue,load_first,channel,warm,updated_valid,updated);
    wire [6:0] phase;wire [3:0] visit_index;reg [1007:0] history;
    wire [2:0] first,issued,retired,inner_zero,outer_zero;
    wire [47:0] tags,retired_tags;wire [8:0] passes,retired_passes;
    wire [1:0] grants;wire has_word,has_ticket,ctl_fault;
    neon_qc267_control #(.GROUPS(GROUPS)) controller(clk,core_reset,!adaptive,{1'b0,has_word && has_ticket},inner_zero,outer_zero,
        grants,issued,first,retired,tags,retired_tags,passes,retired_passes,phase,visit_index,ctl_fault);
    always @(posedge clk) begin
        if(core_reset) history<=0;
        else if(phase==0) history[63*visit_index+:63]<={passes,tags,first,issued};
    end
    wire pair_valid,pair_ready;wire [2047:0] pair_data;reg [6:0] pair_index;
    reg [15:0] written,loaded,granted,freed;reg [83:0] completing;
    wire [15:0] resident_words=written-freed;
    wire room=resident_words<INPUT_SLOTS;
    wire pair_input_ready;
    // The aligner may absorb the first receive beats while the posterior RAMs warm up.
    neon_qc_pair_buffer #(.INPUT_CHUNKS(28)) aligner(clk,rst,in_valid && in_chunks<=28,in_chunks,llrs,pair_input_ready,
        pair_valid,pair_ready,pair_data);
    assign in_ready=pair_input_ready && in_chunks<=28;
    assign pair_ready=!core_reset && room;
    wire put=pair_valid && pair_ready;
    assign has_word=loaded!=granted;
    localparam RELEASE_DELAY=LEAD+464+2;
    reg [RELEASE_DELAY-1:0] release_pipe;
    always @(posedge clk) begin
        if(core_reset) begin
            written<=0;loaded<=0;granted<=0;freed<=0;pair_index<=0;completing<=0;release_pipe<=0;
        end else begin
            completing<={completing[82:0],put && pair_index==127};
            if(completing[83]) loaded<=loaded+1'b1;
            if(put) begin pair_index<=pair_index+1'b1;if(pair_index==127) written<=written+1'b1;end
            granted<=granted+grants;release_pipe<={release_pipe[RELEASE_DELAY-2:0],|grants};
            if(release_pipe[RELEASE_DELAY-1]) freed<=freed+1'b1;
        end
    end
    neon_qc267_first_use input_banks(clk,core_reset,put,pair_index,written[3:0],pair_data,
        phase,visit_index,history,issue,load_first,channel);
    wire [2:0] scan_valid;wire [47:0] scan_tags;wire [5:0] scan_group;wire [3068:0] scan_hard;
    neon_qc267_final_signs terminal(clk,core_reset,phase,visit_index,history,updated,
        inner_zero,outer_zero,scan_valid,scan_tags,scan_group,scan_hard);
    wire outer_valid,outer_ready;wire [1022:0] outer_hard;
    wire [15:0] emitted_tag;wire [2:0] emitted_passes;wire [5:0] emitted_group;wire retirement_fault;
    neon_qc267_retirement ordered(clk,core_reset,first,retired,tags,retired_tags,retired_passes,
        scan_valid,scan_tags,scan_group,scan_hard,has_ticket,retirement_fault,
        outer_valid,outer_ready,outer_hard,emitted_tag,emitted_passes,emitted_group);
    wire outer_fire=outer_valid && outer_ready;
    neon_qc_parallel_payload #(.LOCAL_SHORT(1)) backend(clk,core_reset,sequence_base,outer_valid,outer_hard,outer_ready,
        out_valid,out_ready,payload,keep,out_last,decision,crc_ok,seq_ok,fec_ok);
    assign fault=ctl_fault || retirement_fault;
endmodule

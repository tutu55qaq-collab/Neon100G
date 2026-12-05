    // Simulation-only substitution used by the dispatch timing experiment.
    // Each completed receive word supplies its recorded iteration counts and
    // final decisions. Real admission, layer issue, retirement, BCH, CRC and
    // the application handshakes still execute. This cannot qualify a decoder.
    wire retire;
    wire [CW-1:0] wr_ctx;
    wire [4:0] wr_layer;
    wire [3:0] wr_group;
    assign {channel_occupied,channel_done,channel_ctx}=0;
    assign {snapshot_valid,snapshot_ctx,snapshot_pass}=0;
    wire [CW-1:0] verdict_ctx=verify_ctx;
    wire verdict=verify;
    neon_qc_delay #(.WIDTH(CW+10),.DEPTH(7)) replay_tags(
        clk,{issue,chosen,layer,grp},{retire,wr_ctx,wr_layer,wr_group});
    reg [14:0] replay_events[0:254],word_event[0:C-1];
    reg [1022:0] received_hard[0:14534];
    initial begin
        $readmemh("receive-events.hex",replay_events);
        $readmemh("outer.txt",received_hard);
    end
    always @(posedge clk) begin
        if(!rst && load && pair_index==127)
            word_event[load_ctx]<=replay_events[tb_qc_dispatch.test.loaded_words];
    end
    wire [28:0] bad_rows=passes[verify_ctx]<word_event[verify_ctx][6:4];
    wire [7:0] replay_word=word_event[hard_read_ctx][14:7];
    wire needs_seventh=probe_read && word_event[hard_read_ctx][2:0]==7;
    // For a negative sixth-pass probe, one nonzero syndrome suffices for the
    // controller, which always visits every constituent before deciding.
    assign hard=needs_seventh?1023'd1:received_hard[57*replay_word+hard_read_group];

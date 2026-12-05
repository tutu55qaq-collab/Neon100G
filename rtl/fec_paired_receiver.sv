// The folded word decoder emits one row at a time. Collect an adjacent pair for the
// SLR-local two-row record assembler; validity and backpressure travel with each word.
module neon_fec_paired_receiver(
    input wire clk,rst,input wire [7:0] first_word,input wire [14:0] leading_skip,input wire [63:0] sequence_base,
    input wire in_valid,input wire [4:0] in_chunks,input wire [1791:0] llrs,output wire in_ready,
    output wire out_valid,input wire out_ready,output wire [511:0] payload,output wire [63:0] keep,output wire out_last,
    output wire decision,crc_ok,seq_ok,fec_ok
);
    wire valid_row,row_ready,last_row,word_ok,replayed;
    wire [2:0] iterations;
    wire [255:0] hard;
    neon_product_rx #(.SPAN(3)) front_decoder(clk,rst,in_valid,in_chunks,llrs,in_ready,row_ready,valid_row,last_row,
                                              hard,word_ok,replayed,iterations);
    reg have_first,first_ok;
    reg [255:0] first;
    wire pair_ready;
    assign row_ready=!have_first || pair_ready;
    always @(posedge clk) begin
        if(rst) have_first<=0;
        else if(valid_row && row_ready) begin
            have_first<=!have_first;
            if(!have_first) begin first<=hard;first_ok<=word_ok;end
        end
    end
    neon_fec_paired_payload terminal(clk,rst,first_word,leading_skip,sequence_base,have_first && valid_row,
                                     {hard,first},first_ok && word_ok,last_row,pair_ready,
                                     out_valid,out_ready,payload,keep,out_last,decision,crc_ok,seq_ok,fec_ok);
endmodule

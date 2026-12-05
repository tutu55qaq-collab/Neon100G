// Functional full-word FEC reference with a committed 512-bit application port.
// For a superframe start use first_word=0, leading_skip=0 and its expected first sequence.
module neon_fec_receiver #(parameter SPAN=2)(
    input wire clk,rst,input wire [7:0] first_word,input wire [14:0] leading_skip,input wire [63:0] sequence_base,
    input wire in_valid,input wire [4:0] in_chunks,input wire [1791:0] llrs,output wire in_ready,
    output wire out_valid,input wire out_ready,output wire [511:0] payload,output wire [63:0] keep,output wire out_last,
    output wire decision,crc_ok,seq_ok,fec_ok
);
    wire valid_row,row_ready,last_row,word_ok,replayed;wire [2:0] iterations;wire [255:0] hard;
    neon_product_rx #(.SPAN(SPAN)) front_decoder(clk,rst,in_valid,in_chunks,llrs,in_ready,row_ready,valid_row,last_row,
                                                hard,word_ok,replayed,iterations);
    neon_fec_payload terminal(clk,rst,first_word,leading_skip,sequence_base,valid_row,hard,word_ok,last_row,row_ready,
                              out_valid,out_ready,payload,keep,out_last,decision,crc_ok,seq_ok,fec_ok);
endmodule

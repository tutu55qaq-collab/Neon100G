// The native 100/112-DP-symbol rate buffer holds its read response until all
// 16-LLR chunks have been transferred to the folded QC receiver.
module neon_qc_burst_receiver #(parameter REGISTER_CHECK=0,PIPE_BANKS=0,REGISTER_RECORDS=0,REGISTER_HARD=0)(
    input wire clk,rst,input wire [63:0] sequence_base,input wire in_valid,
    input wire [4:0] in_chunks,input wire [1791:0] llrs,output wire in_ready,
    output wire out_valid,input wire out_ready,output wire [511:0] payload,output wire [63:0] keep,
    output wire out_last,decision,crc_ok,seq_ok,fec_ok
);
    wire fv,fr;wire [4:0] count;wire [1663:0] response;
    neon_llr_rate_fifo #(.PIPE_BANKS(PIPE_BANKS)) front(clk,rst,in_valid,in_chunks,llrs,in_ready,fr,fv,count,response);
    reg [4:0] chunk_index,remaining;
    reg [63:0] chunk;
    wire scalar_ready;
    wire scalar_valid=remaining!=0;
    wire consumed=scalar_valid && scalar_ready;
    wire can_fetch=!scalar_valid || (consumed && remaining==1);
    wire last_chunk=chunk_index+1'b1==count;
    assign fr=can_fetch && last_chunk;
    always @(posedge clk) begin
        if(rst) begin chunk_index<=0;remaining<=0;end
        else if(can_fetch && fv) begin
            chunk<=response[64*chunk_index+:64];remaining<=16;
            chunk_index<=last_chunk?5'd0:chunk_index+1;
        end else if(consumed) begin chunk<=chunk>>4;remaining<=remaining-1;end
    end
    neon_qc_payload_receiver #(.REGISTER_CHECK(REGISTER_CHECK),.REGISTER_RECORDS(REGISTER_RECORDS),.REGISTER_HARD(REGISTER_HARD)) receiver(clk,rst,sequence_base,scalar_valid,chunk[3:0],scalar_ready,
        out_valid,out_ready,payload,keep,out_last,decision,crc_ok,seq_ok,fec_ok);
endmodule

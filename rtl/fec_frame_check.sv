// Fixed 3,536-byte FEC records, lane zero first on the 64-byte input.
// The received sequence, CRC and codeword status each have an independent verdict.
module neon_fec_frame_check(
    input wire clk,rst,input wire [63:0] sequence_base,
    input wire in_valid,input wire [511:0] data,input wire in_fec_ok,output wire in_ready,
    output reg decision_valid,input wire decision_ready,
    output reg crc_ok,sequence_ok,fec_ok,output wire deliver
);
    `include "rtl/fec_crc_masks.svh"
    reg [5:0] beat;
    reg [31:0] crc;
    reg [63:0] expected_seq;
    reg good_sequence,good_code;
    wire [63:0] header;
    for(genvar j=0;j<8;j=j+1) assign header[63-j*8-:8]=data[j*8+:8];
    wire [31:0] received_crc={data[103:96],data[111:104],data[119:112],data[127:120]};
    assign in_ready=!rst && (!decision_valid || decision_ready);
    assign deliver=decision_valid && crc_ok && sequence_ok && fec_ok;
    always @(posedge clk) begin
        if(rst) begin
            beat<=0;crc<=32'hffffffff;expected_seq<=sequence_base;decision_valid<=0;
            good_code<=1;good_sequence<=0;crc_ok<=0;sequence_ok<=0;fec_ok<=0;
        end else begin
            if(decision_valid && decision_ready) decision_valid<=0;
            if(in_valid && in_ready) begin
                if(beat==55) begin
                    crc_ok<=(~neon_crc12({data[95:0],crc})==received_crc);
                    sequence_ok<=good_sequence;fec_ok<=good_code && in_fec_ok;decision_valid<=1;
                    beat<=0;crc<=32'hffffffff;good_code<=1;expected_seq<=expected_seq+1;
                end else begin
                    crc<=neon_crc64({data,crc});beat<=beat+1;good_code<=good_code && in_fec_ok;
                    if(beat==0) good_sequence<=header==expected_seq;
                end
            end
        end
    end
endmodule

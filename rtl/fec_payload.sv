// Collect systematic bits in receive order and propagate a failed word to every
// record it intersects. A superframe contains 512 records across 255 product words.
module neon_fec_records(
    input wire clk,rst,input wire [7:0] first_word,input wire [14:0] leading_skip,
    input wire in_valid,input wire [255:0] hard,input wire word_ok,in_last,output wire in_ready,
    output wire record_valid,input wire record_ready,output wire [511:0] record_data,output wire record_fec_ok
);
    localparam INFO=239*239, USEFUL=512*3536*8, END_WORD=(USEFUL-1)/INFO;
    localparam END_ROW=16+((USEFUL-1)%INFO)/239, END_BITS=1+((USEFUL-1)%INFO)%239;
    reg [7:0] row,word_index;
    reg [14:0] skip;
    reg [5:0] beat;
    reg [9:0] count;
    reg [750:0] pending,invalid_bits;
    // The last beat contains twelve bytes under CRC followed by four received CRC bytes.
    wire narrow=beat==55;
    wire [9:0] take=narrow?10'd128:10'd512;
    assign record_valid=!rst && count>=take;
    wire pop=record_valid && record_ready;
    wire [9:0] kept=count-(pop?take:10'd0);
    wire data_row=row>=16 && row<255;
    wire before_end=word_index<END_WORD || (word_index==END_WORD && row<END_ROW);
    wire partial=word_index==END_WORD && row==END_ROW;
    wire [7:0] useful=!data_row?0:before_end?8'd239:partial?END_BITS:0;
    wire [7:0] removed=skip>=useful?useful:skip[7:0];
    wire [7:0] insert_count=useful-removed;
    assign in_ready=!rst && kept<=751-insert_count;
    wire push=in_valid && in_ready;
    wire [238:0] width_mask=(239'd1<<insert_count)-1'b1;
    wire [238:0] insert=(hard[254:16]>>removed)&width_mask;
    wire [750:0] base=pop?(narrow?(pending>>128):(pending>>512)):pending;
    wire [750:0] flags=pop?(narrow?(invalid_bits>>128):(invalid_bits>>512)):invalid_bits;
    for(genvar b=0;b<512;b=b+1) assign record_data[b]=pending[(b/8)*8+7-b%8];
    assign record_fec_ok=!(|invalid_bits[127:0]) && (narrow || !(|invalid_bits[511:128]));
    always @(posedge clk) begin
        if(rst) begin
            row<=0;word_index<=first_word;skip<=leading_skip;beat<=0;count<=0;pending<=0;invalid_bits<=0;
        end else begin
            if(pop) beat<=narrow?6'd0:beat+1;
            if(push) begin
                row<=row+1;skip<=skip-removed;
                if(in_last) word_index<=word_index==254?8'd0:word_index+1;
            end
            if(pop || push) begin
                count<=kept+(push?insert_count:8'd0);
                pending<=base | ((push?{{512{1'b0}},insert}:751'd0)<<kept);
                invalid_bits<=flags | ((push && !word_ok?{{512{1'b0}},width_mask}:751'd0)<<kept);
            end
        end
    end
endmodule

// A frame becomes readable after all its checks pass. Rejections reuse the
// current write bank. The other bank can deliver an earlier accepted frame.
module neon_checked_payload(
    input wire clk,rst,input wire [63:0] sequence_base,
    input wire record_valid,input wire [511:0] record_data,input wire record_fec_ok,output wire record_ready,
    output reg out_valid,input wire out_ready,output reg [511:0] payload,output reg [63:0] keep,output reg out_last,
    output wire decision,crc_ok,seq_ok,fec_ok
);
    reg [1:0] full;reg write_bank,read_bank,awaiting;
    reg [5:0] write_beat,read_beat;
    (* ram_style="block" *) reg [511:0] storage[0:127];
    wire crc_ready,deliver;
    wire may_write=!awaiting && !full[write_bank];
    assign record_ready=may_write && crc_ready;
    wire push=record_ready && record_valid;
    neon_fec_frame_check checker_unit(clk,rst,sequence_base,record_valid && may_write,record_data,record_fec_ok,
                                      crc_ready,decision,1'b1,crc_ok,seq_ok,fec_ok,deliver);
    wire last_taken=out_valid && out_ready && out_last;
    wire read_next=(!out_valid || out_ready) && full[read_bank] && !last_taken;
    wire [63:0] read_keep=read_beat==0?64'hffffffffffffff00:read_beat==55?64'h0000000000000fff:64'hffffffffffffffff;
    always @(posedge clk) begin
        if(push) storage[{write_bank,write_beat}]<=record_data;
        if(read_next) payload<=storage[{read_bank,read_beat}];
        if(rst) begin
            full<=0;write_bank<=0;read_bank<=0;awaiting<=0;write_beat<=0;read_beat<=0;
            out_valid<=0;out_last<=0;keep<=0;
        end else begin
            if(push) begin
                write_beat<=write_beat==55?6'd0:write_beat+1;
                if(write_beat==55) awaiting<=1;
            end
            if(decision) begin
                awaiting<=0;
                if(deliver) begin full[write_bank]<=1;write_bank<=!write_bank;end
            end
            if(last_taken) begin full[read_bank]<=0;read_bank<=!read_bank;end
            if(!out_valid || out_ready) out_valid<=read_next;
            if(read_next) begin
                keep<=read_keep;out_last<=read_beat==55;read_beat<=read_beat==55?6'd0:read_beat+1;
            end
        end
    end
endmodule

module neon_fec_payload(
    input wire clk,rst,input wire [7:0] first_word,input wire [14:0] leading_skip,input wire [63:0] sequence_base,
    input wire in_valid,input wire [255:0] hard,input wire word_ok,in_last,output wire in_ready,
    output wire out_valid,input wire out_ready,output wire [511:0] payload,output wire [63:0] keep,output wire out_last,
    output wire decision,crc_ok,seq_ok,fec_ok
);
    wire rv,rr,rf;wire [511:0] data;
    neon_fec_records pack(clk,rst,first_word,leading_skip,in_valid,hard,word_ok,in_last,in_ready,rv,rr,data,rf);
    neon_checked_payload output_buffer(clk,rst,sequence_base,rv,data,rf,rr,out_valid,out_ready,payload,keep,out_last,
                                       decision,crc_ok,seq_ok,fec_ok);
endmodule

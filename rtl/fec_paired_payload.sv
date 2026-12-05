// Two neighboring decoded rows enter together. The ring stores complete 128-bit
// fragments, the greatest common divisor of a record and the 512-bit CRC input.
module neon_fec_paired_records(
    input wire clk,rst,input wire [7:0] first_word,input wire [14:0] leading_skip,
    input wire in_valid,input wire [511:0] hard,input wire word_ok,in_last,output wire in_ready,
    output reg record_valid,input wire record_ready,output wire [511:0] record_data,output wire record_fec_ok
);
    localparam INFO=239*239, LAST_BIT=512*3536*8-1, LAST_WORD=LAST_BIT/INFO;
    localparam LAST_ROW=16+(LAST_BIT%INFO)/239, LAST_PAIR=LAST_ROW/2, FINAL_BITS=(LAST_BIT%INFO)%239+1;
    reg [6:0] row_pair;
    reg [7:0] word_index;
    wire useful=row_pair>=8 && (word_index<LAST_WORD || (word_index==LAST_WORD && row_pair<=LAST_PAIR));
    wire final_pair=word_index==LAST_WORD && row_pair==LAST_PAIR;
    wire single_row=row_pair==127;
    wire [8:0] input_bits=single_row?9'd239:final_pair?239+FINAL_BITS:9'd478;
    wire [238:0] second=single_row?239'd0:final_pair?{{(239-FINAL_BITS){1'b0}},hard[272+:FINAL_BITS]}:hard[510:272];

    always @(posedge clk) begin
        if(rst) begin row_pair<=0;word_index<=first_word;end
        else if(in_valid && in_ready) begin
            row_pair<=row_pair+1;
            if(in_last) word_index<=word_index==254?8'd0:word_index+1;
        end
    end
    neon_fec_record_fragments #(.WIDTH(478)) fragments(clk,rst,leading_skip,in_valid && useful,
        {second,hard[254:16]},{1'b0,input_bits},word_ok,in_ready,record_valid,record_ready,record_data,record_fec_ok);
endmodule

// Input bits are in receive order, LSB first. Bits above input_bits must be
// zero. The product and QC assemblers share the 128-bit-fragment ring and CRC port.
module neon_fec_record_fragments #(parameter WIDTH=512)(
    input wire clk,rst,input wire [14:0] leading_skip,input wire in_valid,input wire [WIDTH-1:0] values,
    input wire [9:0] input_bits,input wire word_ok,output wire in_ready,output reg record_valid,
    input wire record_ready,output wire [511:0] record_data,output wire record_fec_ok
);
    reg [6:0] offset;
    wire [9:0] total={3'b0,offset}+input_bits;
    reg [6:0] occupied;
    reg advance;
    assign in_ready=advance && !rst;
    wire push=in_ready && in_valid;
    reg [2:0] valid_pipe,bad_pipe;
    reg [WIDTH-1:0] source;
    reg [6:0] align0;
    reg [3:0] align1;
    reg [2:0] count0,count1,count2;
    reg [2:0] has_tail;
    reg [639:0] shifted1,shifted2;
    always @(posedge clk) begin
        if(rst) begin
            offset<=-leading_skip[6:0];
            valid_pipe<=0;advance<=1;
        end else begin
            // At most four fragments arrive per cycle. Eight free slots cover this registered credit.
            advance<=occupied<=56;
            if(push) offset<=total[6:0];
            if(advance) begin
                valid_pipe<={valid_pipe[1:0],push};
                bad_pipe<={bad_pipe[1:0],!word_ok};
                has_tail<={has_tail[1:0],|total[6:0]};
                source<=values;align0<=offset;count0<=total[9:7];
                shifted1<={{(640-WIDTH){1'b0}},source}<<align0[2:0];
                align1<=align0[6:3];count1<=count0;
                shifted2<=shifted1<<{align1,3'b000};count2<=count1;
            end
        end
    end

    reg [127:0] tail;
    reg tail_bad;
    wire [2:0] written=advance && valid_pipe[2]?count2:3'd0;
    wire [515:0] fragments;
    assign fragments[128:0]={bad_pipe[2] || tail_bad,shifted2[127:0]|tail};
    for(genvar f=1;f<4;f=f+1)
        assign fragments[f*129+:129]={bad_pipe[2],shifted2[f*128+:128]};
    reg [5:0] write_pos,read_pos,beat;
    reg [7:0] discard;
    wire discarding=|discard;
    wire [2:0] needed=discarding?(discard>=4?3'd4:discard[2:0]):(beat==55?3'd1:3'd4);
    wire can_buffer=!record_valid || record_ready;
    wire pop=!rst && occupied>=needed && (discarding || can_buffer);
    wire issue=pop && !discarding;
    always @(posedge clk) begin
        if(rst) begin
            tail<=0;tail_bad<=0;occupied<=0;write_pos<=0;read_pos<=0;beat<=0;record_valid<=0;
            discard<=({1'b0,leading_skip}+16'd127)>>7;
        end else begin
            occupied<=occupied+written-(pop?needed:3'd0);
            if(written!=0) begin
                tail<=shifted2[count2*128+:128];
                tail_bad<=has_tail[2] && bad_pipe[2];
                write_pos<=write_pos+written;
            end
            if(pop) begin
                read_pos<=read_pos+needed;
                if(discarding) discard<=discard-needed;
                else beat<=beat==55?6'd0:beat+1;
            end
            if(can_buffer) record_valid<=issue;
        end
    end

    wire [515:0] bank_outputs;
    reg [1:0] out_first;
    reg out_narrow;
    always @(posedge clk) if(issue) begin out_first<=read_pos[1:0];out_narrow<=beat==55;end
    for(genvar b=0;b<4;b=b+1) begin : bank
        localparam [1:0] NUMBER=b;
        wire [1:0] relative=NUMBER-write_pos[1:0];
        wire [3:0] wa=write_pos[5:2]+(NUMBER<write_pos[1:0]);
        wire [3:0] ra=read_pos[5:2]+(NUMBER<read_pos[1:0]);
        (* ram_style="distributed" *) reg [128:0] mem[0:15];
        reg [128:0] q;
        always @(posedge clk) begin
            if(!rst && relative<written) mem[wa]<=fragments[relative*129+:129];
            if(issue) q<=mem[ra];
        end
        assign bank_outputs[129*b+:129]=q;
    end
    wire [3:0] fragment_bad;
    for(genvar j=0;j<4;j=j+1) begin : output_fragment
        wire [1:0] which=out_first+j;
        wire [128:0] chunk=bank_outputs[which*129+:129];
        assign fragment_bad[j]=chunk[128];
        for(genvar k=0;k<128;k=k+1) assign record_data[128*j+k]=chunk[(k/8)*8+7-k%8];
    end
    assign record_fec_ok=!fragment_bad[0] && (out_narrow || !(|fragment_bad[3:1]));
endmodule

module neon_fec_paired_payload(
    input wire clk,rst,input wire [7:0] first_word,input wire [14:0] leading_skip,input wire [63:0] sequence_base,
    input wire in_valid,input wire [511:0] hard,input wire word_ok,in_last,output wire in_ready,
    output wire out_valid,input wire out_ready,output wire [511:0] payload,output wire [63:0] keep,output wire out_last,
    output wire decision,crc_ok,seq_ok,fec_ok
);
    wire valid,ready,good;
    wire [511:0] data;
    neon_fec_paired_records pack(clk,rst,first_word,leading_skip,in_valid,hard,word_ok,in_last,in_ready,
                                 valid,ready,data,good);
    neon_checked_payload terminal(clk,rst,sequence_base,valid,data,good,ready,out_valid,out_ready,payload,keep,
                                  out_last,decision,crc_ok,seq_ok,fec_ok);
endmodule

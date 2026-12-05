// One complete (deinterleaved) outer constituent per input transfer.
// Two independent QC word buffers keep a word provisional until all 57
// constituent verdicts have arrived. All corrections are applied at readout.
module neon_qc_parallel_payload #(parameter LOCAL_SHORT=0)(
    input wire clk,rst,input wire [63:0] sequence_base,
    input wire in_valid,input wire [1022:0] hard,output wire in_ready,
    output wire out_valid,input wire out_ready,output wire [511:0] payload,output wire [63:0] keep,
    output wire out_last,decision,crc_ok,seq_ok,fec_ok
);
    `include "rtl/qc_outer_masks.svh"
    reg write_bank,fix_bank,read_bank,half;
    reg [5:0] write_group,fix_group,read_group;
    reg [1:0] busy,full,good;
    reg all_good;
    assign in_ready=!rst && (write_group!=0 || !busy[write_bank]);
    wire push=in_valid && in_ready;
    wire [1023:0] data={1'b0,write_group==56?{199'd0,hard[823:0]}:hard};
    reg [1:0] pv,shortened;
    wire [19:0] syndrome;
    for(genvar s=0;s<20;s=s+1) begin : parity_bit
        localparam [1023:0] MASK={1'b0,qc_bch_mask(s)};
        if(LOCAL_SHORT) begin : split
            // Bits 824..1022 only contribute to full-length constituents.
            // Combine their parity after the two local XOR stages.
            wire [1023:0] raw={1'b0,hard};
            reg [25:0] low;reg [6:0] high;
            for(genvar p=0;p<26;p=p+1) begin
                localparam [31:0] M=MASK[32*p+:32]&(p==25?32'h00ffffff:32'hffffffff);
                always @(posedge clk) low[p]<=^(raw[32*p+:32]&M);
            end
            for(genvar p=25;p<32;p=p+1) begin
                localparam [31:0] M=MASK[32*p+:32]&(p==25?32'hff000000:32'hffffffff);
                always @(posedge clk) high[p-25]<=^(raw[32*p+:32]&M);
            end
            wire [31:0] padded={6'd0,low};
            reg [3:0] low_group;reg upper;
            for(genvar p=0;p<4;p=p+1) always @(posedge clk) low_group[p]<=^padded[8*p+:8];
            always @(posedge clk) upper<=^high;
            assign syndrome[s]=(^low_group)^(upper && !shortened[1]);
        end else begin : mask_input
            reg [31:0] a;reg [3:0] b;
            for(genvar p=0;p<32;p=p+1) always @(posedge clk) a[p]<=^(data[32*p+:32]&MASK[32*p+:32]);
            for(genvar p=0;p<4;p=p+1) always @(posedge clk) b[p]<=^a[8*p+:8];
            assign syndrome[s]=^b;
        end
    end
    always @(posedge clk) begin
        if(rst) pv<=0;else pv<={pv[0],push};
        shortened<={shortened[0],write_group==56};
    end
    wire located;wire [1:0] status;wire [9:0] root_a,root_b;
    neon_qc_outer_locator locator(clk,rst,pv[1],syndrome[9:0],syndrome[19:10],shortened[1],located,status,root_a,root_b);
    (* ram_style="block" *) reg [1002:0] memory[0:127];
    (* ram_style="distributed" *) reg [21:0] fixes[0:127];
    reg [1002:0] raw_q;reg [21:0] fix_q;
    reg half_q,good_q,short_q,partial_q,q_valid;
    reg [7:0] word_index;
    wire pack_ready;
    wire advance=!q_valid || pack_ready;
    wire fetch=advance && full[read_bank];
    localparam FINAL_WORD=(512*3536*8-1)/56972;
    localparam LAST_BITS=512*3536*8-FINAL_WORD*56972;
    localparam FINAL_GROUP=(LAST_BITS-1)/1003,PARTIAL=LAST_BITS-FINAL_GROUP*1003-512;
    wire useful=word_index<FINAL_WORD || (word_index==FINAL_WORD && read_group<=FINAL_GROUP);
    always @(posedge clk) begin
        if(push) memory[{write_bank,write_group}]<=hard[1022:20];
        if(located) fixes[{fix_bank,fix_group}]<={status,root_a,root_b};
        if(fetch) begin
            raw_q<=memory[{read_bank,read_group}];fix_q<=fixes[{read_bank,read_group}];
            half_q<=half;good_q<=good[read_bank];short_q<=read_group==56;
            partial_q<=word_index==FINAL_WORD && read_group==FINAL_GROUP;
        end
        if(rst) begin
            write_bank<=0;fix_bank<=0;read_bank<=0;write_group<=0;fix_group<=0;read_group<=0;
            busy<=0;full<=0;good<=0;all_good<=1;half<=0;word_index<=0;q_valid<=0;
        end else begin
            if(advance) q_valid<=fetch && useful;
            if(push) begin
                if(write_group==0) busy[write_bank]<=1;
                write_group<=write_group==56?6'd0:write_group+1;
                if(write_group==56) write_bank<=!write_bank;
            end
            if(located) begin
                all_good<=all_good && status!=0;
                fix_group<=fix_group==56?6'd0:fix_group+1;
                if(fix_group==56) begin
                    full[fix_bank]<=1;good[fix_bank]<=all_good && status!=0;
                    all_good<=1;fix_bank<=!fix_bank;
                end
            end
            if(fetch) begin
                half<=!half;
                if(half) begin
                    read_group<=read_group==56?6'd0:read_group+1;
                    if(read_group==56) begin
                        busy[read_bank]<=0;full[read_bank]<=0;read_bank<=!read_bank;
                        word_index<=word_index==254?8'd0:word_index+1;
                    end
                end
            end
        end
    end
    wire [9:0] length=!half_q?10'd512:partial_q?PARTIAL:short_q?10'd292:10'd491;
    wire [511:0] corrected;
    for(genvar j=0;j<512;j=j+1) begin : bit_output
        wire [9:0] index=half_q?532+j:20+j;
        wire flip=(fix_q[21] && fix_q[19:10]==index) || (fix_q[21:20]==3 && fix_q[9:0]==index);
        wire value;
        if(j<491) assign value=half_q?raw_q[512+j]:raw_q[j];
        else assign value=!half_q && raw_q[j];
        assign corrected[j]=j<length && (value^flip);
    end
    wire rv,rr,rf;wire [511:0] record_data;
    neon_fec_record_fragments fragments(clk,rst,15'd0,q_valid,corrected,length,good_q,pack_ready,rv,rr,record_data,rf);
    neon_checked_payload terminal(clk,rst,sequence_base,rv,record_data,rf,rr,out_valid,out_ready,payload,keep,out_last,
                                  decision,crc_ok,seq_ok,fec_ok);
endmodule

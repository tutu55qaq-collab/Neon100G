// Unpack the systematic portion of the 57 BCH words from the same diagonal
// memory used for their syndrome scan. A word becomes visible only after the
// locator has returned all 57 results, including the shortened constituent.
module neon_qc267_natural_payload(input wire clk,rst,input wire [63:0] sequence_base,
    input wire in_valid,input wire [511:0] natural_bits,output wire in_ready,
    output wire out_valid,input wire out_ready,output wire [511:0] payload,output wire [63:0] keep,
    output wire out_last,decision,crc_ok,seq_ok,fec_ok);
    wire scan;wire [455:0] bytes;wire [6:0] tick;wire [3:0] scan_slot;
    wire syndromes;wire [5:0] syndrome_group;wire [3:0] syndrome_slot;
    wire [9:0] s1,s3;
    neon_qc267_byte_syndromes parity(clk,rst,scan,tick,scan_slot,bytes,syndromes,syndrome_group,syndrome_slot,s1,s3);
    wire located;wire [1:0] status;wire [9:0] root_a,root_b;
    neon_qc_outer_locator locator(clk,rst,syndromes,s1,s3,syndrome_group==56,located,status,root_a,root_b);

    reg [15:0] complete,good;
    reg [3:0] fix_slot,read_slot;
    reg [5:0] fix_group,read_group;
    reg read_half,all_good;
    wire replay_ready;
    wire fetch=complete[read_slot] && replay_ready;
    wire rv,rh;wire [5:0] rg;wire [3:0] rs;wire [511:0] raw;
    wire can_read;
    neon_qc267_natural_store storage(.clk(clk),.rst(rst),.iv(in_valid),.natural_bits(natural_bits),
        .ir(in_ready),.ov(scan),.ready(1'b1),.pieces(bytes),.byte_tick(tick),.slot(scan_slot),
        .replay(complete[read_slot]),.replay_slot(read_slot),.replay_group(read_group),.replay_half(read_half),
        .replay_ready(replay_ready),.payload_ready(can_read),.payload_valid(rv),.raw_payload(raw),
        .payload_slot(rs),.payload_group(rg),.payload_half(rh));

    (* ram_style="block" *) reg [21:0] fixes[0:1023];
    always @(posedge clk) if(located) fixes[{fix_slot,fix_group}]<={status,root_a,root_b};
    always @(posedge clk) begin
        if(rst) begin
            complete<=0;good<=0;fix_slot<=0;read_slot<=0;fix_group<=0;read_group<=0;
            read_half<=0;all_good<=1;
        end else begin
            if(located) begin
                if(fix_group==56) begin
                    complete[fix_slot]<=1;good[fix_slot]<=all_good && status!=0;
                    fix_slot<=fix_slot+1'b1;fix_group<=0;all_good<=1;
                end else begin fix_group<=fix_group+1'b1;all_good<=all_good && status!=0;end
            end
            if(fetch) begin
                read_half<=!read_half;
                if(read_half && read_group==56) begin
                    complete[read_slot]<=0;read_slot<=read_slot+1'b1;read_group<=0;
                end else if(read_half) read_group<=read_group+1'b1;
            end
        end
    end

    localparam LAST_BITS=512*3536*8-254*56972, LAST_GROUP=(LAST_BITS-1)/1003;
    localparam FINAL_LENGTH=LAST_BITS-1003*LAST_GROUP;
    reg [7:0] word_no;
    wire [2:0] delta=3'd4-rg[2:0];
    wire [9:0] first_len=10'd512-delta;
    wire [9:0] full_len=rg==56 ? 10'd804 : 10'd1003;
    wire [9:0] allowed=word_no!=254 || rg<LAST_GROUP ? full_len : rg==LAST_GROUP ? FINAL_LENGTH : 0;
    wire [9:0] length=rh ? (allowed>first_len?allowed-first_len:10'd0) : (allowed<first_len?allowed:first_len);
    wire packed_ready;
    reg v0,vloc,v1;reg [511:0] raw0,raw_loc,bits1;reg [21:0] fix0;
    reg [2:0] skip0,skip_loc;reg [9:0] base0,length0,length_loc,length1;
    reg good0,good_loc,good1;reg [1:0] status_loc;reg [10:0] offset_a,offset_b;
    assign can_read=!v1 || packed_ready;
    always @(posedge clk) begin
        if(rst) begin word_no<=0;v0<=0;vloc<=0;v1<=0;end
        else if(can_read) begin
            v0<=rv && length!=0;vloc<=v0;v1<=vloc;
            if(rv && rg==56 && rh) word_no<=word_no==254?8'd0:word_no+1'b1;
        end
        if(can_read) begin
            raw0<=raw;fix0<=fixes[{rs,rg}];good0<=good[rs];good_loc<=good0;good1<=good_loc;
            skip0<=rh?3'd0:delta;base0<=(rh?10'd532:10'd20)-delta;
            length0<=length;length_loc<=length0;length1<=length_loc;
            // Separate the BRAM and carry-chain delay from the 512 correction sites.
            raw_loc<=raw0;skip_loc<=skip0;status_loc<=fix0[21:20];
            offset_a<={1'b0,fix0[19:10]}-{1'b0,base0};
            offset_b<={1'b0,fix0[9:0]}-{1'b0,base0};
        end
    end
    // Express roots relative to the current half. Bits outside the half
    // underflow or reach 512; the range comparisons suppress them.
    wire [511:0] corrected,aligned;
    for(genvar j=0;j<512;j=j+1) begin : bit_correction
        wire flip_a=status_loc[1] && offset_a==j;
        wire flip_b=status_loc==3 && offset_b==j;
        assign corrected[j]=raw_loc[j]^flip_a^flip_b;
        always @(posedge clk) if(can_read) bits1[j]<=j<length_loc && aligned[j];
    end
    assign aligned=corrected>>skip_loc;
    wire record_valid,record_ready,record_ok;wire [511:0] record_bits;
    neon_fec_record_fragments fragments(clk,rst,15'd0,v1,bits1,length1,good1,packed_ready,
        record_valid,record_ready,record_bits,record_ok);
    neon_checked_payload terminal(clk,rst,sequence_base,record_valid,record_bits,record_ok,record_ready,
        out_valid,out_ready,payload,keep,out_last,decision,crc_ok,seq_ok,fec_ok);
endmodule

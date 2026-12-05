// Serialize the received QC information into fixed 3,536-byte wire records.
// Propagate the outer-word verdict across record and codeword boundaries.
module neon_qc_bit_records(
    input wire clk,rst,input wire info_valid,info_bit,word_ok,info_last,output wire info_ready,
    output reg record_valid,input wire record_ready,output wire [511:0] data,output reg fec_ok
);
    reg [510:0] previous_bits;
    reg [511:0] record_bits;
    reg [8:0] position,frame_index;
    reg [7:0] word_index;
    reg [5:0] beat;
    reg good,padding;
    wire final_beat=beat==55;
    wire beat_end=final_beat?position==127:position==511;
    assign info_ready=!rst && (!record_valid || record_ready);
    for(genvar j=0;j<512;j=j+1)
        assign data[j]=record_bits[(j/8)*8+7-j%8];
    always @(posedge clk) begin
        if(rst) begin
            record_valid<=0;fec_ok<=0;position<=0;beat<=0;good<=1;
            frame_index<=0;padding<=0;word_index<=0;
        end else begin
            if(record_valid && record_ready) record_valid<=0;
            if(info_valid && info_ready) begin
                if(info_last) word_index<=word_index==254?8'd0:word_index+1;
                if(!padding) begin
                    if(beat_end) begin
                        if(final_beat) record_bits<={384'd0,info_bit,previous_bits[126:0]};
                        else record_bits<={info_bit,previous_bits};
                        record_valid<=1;fec_ok<=good && word_ok;good<=1;position<=0;
                        beat<=final_beat?6'd0:beat+1;
                        if(final_beat) begin
                            frame_index<=frame_index+1;
                            if(frame_index==511) padding<=1;
                        end
                    end else begin
                        previous_bits[position]<=info_bit;position<=position+1;good<=good && word_ok;
                    end
                end
                if(info_last && word_index==254) padding<=0;
            end
        end
    end
endmodule

module neon_qc_elastic_boundary #(parameter W=1)(input wire clk,rst,iv,input wire [W-1:0] id,
    output wire ir,output wire ov,output wire [W-1:0] od,input wire outr);
    reg [1:0] used;reg [W-1:0] head,tail;
    assign ir=!used[1];assign ov=|used;assign od=head;
    wire put=iv && ir,take=ov && outr;
    always @(posedge clk) begin
        if(rst) used<=0;
        else begin
            case({put,take})
                2'b10: used<=used+1'b1;
                2'b01: used<=used-1'b1;
                default: used<=used;
            endcase
            if(put && (!ov || take)) head<=id;
            else if(take) head<=tail;
            if(put && ov && !take) tail<=id;
        end
    end
endmodule

module neon_qc_payload_receiver #(parameter REGISTER_CHECK=0,SEVEN_PASSES=0,REGISTER_RECORDS=0,REGISTER_HARD=0)(
    input wire clk,rst,input wire [63:0] sequence_base,input wire in_valid,
    input wire signed [3:0] llr,output wire in_ready,
    output wire out_valid,input wire out_ready,output wire [511:0] payload,output wire [63:0] keep,
    output wire out_last,decision,crc_ok,seq_ok,fec_ok
);
    wire hv,hr,hb,hl,iv,ir,ib,il,word_ok,rv,rr,rf;
    wire [2:0] iterations;
    wire [511:0] data;
    neon_qc_layered_word #(.REGISTER_CHECK(REGISTER_CHECK),.SEVEN_PASSES(SEVEN_PASSES)) inner_word(clk,rst,in_valid,llr,in_ready,hv,hr,hb,hl,iterations);
    wire bv,bb,br;
    if(REGISTER_HARD) begin
        neon_qc_elastic_boundary hard_boundary(clk,rst,hv,hb,hr,bv,bb,br);
    end else begin assign {bv,bb}={hv,hb};assign hr=br;end
    neon_qc_outer_word outer_word(clk,rst,bv,bb,br,iv,ir,ib,il,word_ok);
    neon_qc_bit_records records(clk,rst,iv,ib,word_ok,il,ir,rv,rr,data,rf);
    wire av,ar,af;wire [511:0] ad;
    if(REGISTER_RECORDS) begin : record_boundary
        // The second slot absorbs the transfer already in flight when the
        // application stops. Only local occupancy drives the writer's ready.
        neon_qc_elastic_boundary #(.W(513)) cut(clk,rst,rv,{rf,data},rr,av,{af,ad},ar);
    end else begin
        assign av=rv;assign rr=ar;assign {af,ad}={rf,data};
    end
    neon_checked_payload application(clk,rst,sequence_base,av,ad,af,ar,out_valid,out_ready,
                                     payload,keep,out_last,decision,crc_ok,seq_ok,fec_ok);
endmodule

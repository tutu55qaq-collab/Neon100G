`timescale 1ns/1ps
module tb_fec_payload #(parameter FULL=0,PAIRED=0,SUPERFRAME=0);
    reg clk=0,rst=1,iv=0,ord=0;reg [7:0] first_word;reg [14:0] skip;reg [63:0] base;
    reg [4:0] chunks;reg [1791:0] llrs;reg [255:0] row,next_row;reg good,last;
    wire ir,ov,ol,dv,crc,seq,fec,row_fire;wire [511:0] data;wire [63:0] keep;
    if(FULL==2) begin : integrated_paired
        neon_fec_paired_receiver receiver(clk,rst,first_word,skip,base,iv,chunks,llrs,ir,ov,ord,data,keep,ol,dv,crc,seq,fec);
        assign row_fire=receiver.valid_row && receiver.row_ready;
    end else if(FULL) begin : integrated
        neon_fec_receiver receiver(clk,rst,first_word,skip,base,iv,chunks,llrs,ir,ov,ord,data,keep,ol,dv,crc,seq,fec);
        assign row_fire=receiver.valid_row && receiver.row_ready;
    end else if(PAIRED) begin : paired
        neon_fec_paired_payload receiver(clk,rst,first_word,skip,base,iv,{next_row,row},good,last,ir,
                                         ov,ord,data,keep,ol,dv,crc,seq,fec);
        assign row_fire=iv && ir;
    end else begin : records
        neon_fec_payload receiver(clk,rst,first_word,skip,base,iv,row,good,last,ir,ov,ord,data,keep,ol,dv,crc,seq,fec);
        assign row_fire=iv && ir;
    end
    always #1.6 clk=~clk;
    localparam MAX_ROWS=(PAIRED || SUPERFRAME)?255*256:1536,MAX_FRAMES=(PAIRED || SUPERFRAME)?512:16;
    reg [1023:0] soft_rows[0:MAX_ROWS-1];reg [255:0] hard_rows[0:MAX_ROWS-1];reg [0:0] row_ok[0:MAX_ROWS-1];
    reg [2:0] verdict[0:MAX_FRAMES-1];reg [511:0] expected[0:MAX_FRAMES*56-1];integer delivered_frame[0:MAX_FRAMES-1];
    reg held;reg [576:0] saved;reg [63:0] mask;
    integer fd,id,nrows,frames,fields,ticks,sent,notices,read_rows,delivered,bytes_out,word,beat;
    integer allowed,rejected,ibp,obp,all_frames=0,all_bytes=0,groups=0;
    initial begin
        fd=$fopen("payload-input.txt","r");if(!fd) $fatal(1,"Missing payload vectors");
        fields=$fscanf(fd,"%d %d %d %h %d %d\n",id,first_word,skip,base,nrows,frames);
        while(fields==6) begin
            for(integer i=0;i<nrows;i=i+1)
                if($fscanf(fd,"%d %h %h\n",row_ok[i],soft_rows[i],hard_rows[i])!=3) $fatal(1,"Missing codeword row");
            allowed=0;
            for(integer i=0;i<frames;i=i+1) begin
                if($fscanf(fd,"%b\n",verdict[i])!=1) $fatal(1,"Missing verdict");
                if(&verdict[i]) begin delivered_frame[allowed]=i;allowed+=1;end
                for(integer j=0;j<56;j=j+1)
                    if($fscanf(fd,"%h\n",expected[56*i+j])!=1) $fatal(1,"Missing payload reference");
            end
            rst=1;iv=0;ord=0;repeat(4) @(negedge clk);rst=0;
            ticks=0;sent=0;notices=0;read_rows=0;delivered=0;bytes_out=0;beat=0;ibp=0;obp=0;held=0;rejected=0;
            while(read_rows<nrows || notices<frames || delivered<allowed) begin
                @(negedge clk);
                // The four-round rate run has a perpetually ready application interface.
                ord=SUPERFRAME || (FULL?(id==2 || ticks%53!=4):((PAIRED && (id==2 || id==5)) || ticks%571>=360));
                if(FULL) begin
                    iv=sent<nrows*16;chunks=nrows*16-sent<26?nrows*16-sent:26;llrs=0;
                    for(integer j=0;j<26;j=j+1) if(j<chunks) llrs[64*j+:64]=soft_rows[(sent+j)/16][64*((sent+j)%16)+:64];
                end else begin
                    iv=sent<nrows && (!PAIRED || id!=3 || ticks%11<8);row=iv?hard_rows[sent]:0;good=iv?row_ok[sent]:0;
                    next_row=PAIRED && iv?hard_rows[sent+1]:0;last=sent%256==(PAIRED?254:255);
                    if(PAIRED && iv && good!==row_ok[sent+1]) $fatal(1,"Unequal word status in paired rows");
                end
                @(posedge clk);
                if(iv && ir) sent+=FULL?chunks:(PAIRED?2:1);
                if(iv && !ir) ibp+=1;
                if(row_fire) read_rows+=PAIRED?2:1;
                if(dv) begin
                    if(notices>=frames || {crc,seq,fec}!==verdict[notices]) $fatal(1,"Group %d verdict %d",id,notices);
                    if(!(&verdict[notices])) rejected+=1;
                    notices+=1;
                end
                if(held && (!ov || {data,keep,ol}!==saved)) $fatal(1,"Application output changed during a stall");
                held=ov && !ord;if(held) begin saved={data,keep,ol};obp+=1;end
                if(ov && ord) begin
                    if(delivered>=allowed || notices<=delivered_frame[delivered]) $fatal(1,"Uncommitted frame reached application");
                    word=56*delivered_frame[delivered]+beat;
                    mask=beat==0?64'hffffffffffffff00:beat==55?64'hfff:64'hffffffffffffffff;
                    if(keep!==mask || ol!==(beat==55)) $fatal(1,"Invalid application byte enables");
                    for(integer j=0;j<64;j=j+1) if(mask[j]) begin
                        if(data[8*j+:8]!==expected[word][8*j+:8]) $fatal(1,"Group %d payload byte %d",id,bytes_out);
                        bytes_out+=1;
                    end
                    if(ol) begin delivered+=1;beat=0;end else beat+=1;
                end
                ticks+=1;if(ticks>700000) $fatal(1,"Group %d timeout words_in=%d decisions=%d bytes=%d",id,read_rows,notices,bytes_out);
            end
            if(bytes_out!=allowed*3524 || read_rows!=nrows || (FULL && id==2 && obp!=0)) $fatal(1,"Application accounting");
            $display("NEON_PAYLOAD_CASE id=%0d frames=%0d rejected=%0d delivered=%0d bytes=%0d ticks=%0d in_stalls=%0d out_stalls=%0d",
                     id,notices,rejected,delivered,bytes_out,ticks,ibp,obp);
            all_frames+=notices;all_bytes+=bytes_out;groups+=1;
            // Keep the final transfer stable through the sampling edge for the DUT and observers.
            @(negedge clk);iv=0;ord=0;
            fields=$fscanf(fd,"%d %d %d %h %d %d\n",id,first_word,skip,base,nrows,frames);
        end
        $display("NEON_PAYLOAD_PASS groups=%0d frames=%0d bytes=%0d",groups,all_frames,all_bytes);$finish;
    end
endmodule
module tb_fec_receiver;tb_fec_payload #(.FULL(1)) test();endmodule
module tb_fec_paired_payload;tb_fec_payload #(.PAIRED(1)) test();endmodule
module tb_fec_paired_receiver;tb_fec_payload #(.FULL(2)) test();endmodule

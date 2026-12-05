`timescale 1ns/1ps
module tb_qc_full #(parameter OUTER_EARLY=0,LINK_BANKS=0,POSTERIOR_CAP=0,HELPER_PERIOD=17,OLDEST_HELPER=0,BALANCE_WORK=0,SCATTER_HELPER=0,FOLD_HELPER=0,FOLD_MAIN=0,MAIN_QUEUE=0,PREFETCH_MAIN=0);
    integer WORDS,FRAMES,START_FRAME,END_FRAME,adaptive_integer;
    reg ADAPTIVE;
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg [4:0] chunks=0;reg [1791:0] llrs=0;
    wire ir,ov,last,decision,crc,seq,fec;wire [511:0] data;wire [63:0] keep;
    neon_qc_full_receiver #(.OUTER_EARLY(OUTER_EARLY),.LINK_BANKS(LINK_BANKS),.POSTERIOR_CAP(POSTERIOR_CAP),.COMPACT(POSTERIOR_CAP==31),
                            .HELPER_PERIOD(HELPER_PERIOD),.OLDEST_HELPER(OLDEST_HELPER),.BALANCE_WORK(BALANCE_WORK),.SCATTER_HELPER(SCATTER_HELPER),.FOLD_HELPER(FOLD_HELPER),.FOLD_MAIN(FOLD_MAIN),.MAIN_QUEUE(MAIN_QUEUE),.PREFETCH_MAIN(PREFETCH_MAIN)) dut(clk,rst,ADAPTIVE,64'h100000000,chunks!=0,chunks,llrs,ir,ov,1'b1,data,keep,
                              last,decision,crc,seq,fec);
    integer fd,outer_file,status_file,app_file,received_file,config_file,frame_times,word_times;
    integer cycles=0,stalls=0,llr_count=0,outer_count=0,frames=0,decisions=0,bytes=0;
    integer start_tick=0,start_bytes=0,end_tick=0,end_bytes=0,first_app=0;
    integer status,read_count,read_byte;
    reg [1022:0] expected;reg [1022:0] observed;
    reg advance=1;
    integer loaded_words=0;
    always @(posedge clk) if(!rst && dut.put && dut.pair_index==127) loaded_words<=loaded_words+1;
    initial begin
        config_file=$fopen("case.txt","r");
        if(!config_file || $fscanf(config_file,"%d %d %d %d %d",WORDS,FRAMES,START_FRAME,END_FRAME,adaptive_integer)!=5)
            $fatal(1,"case header");
        ADAPTIVE=adaptive_integer!=0;
        fd=$fopen("ingress.txt","r");outer_file=$fopen("outer.txt","r");
        status_file=$fopen("passes.txt","r");app_file=$fopen("app.bin","rb");
        received_file=$fopen("received-app.bin","wb");
        frame_times=$fopen("frame-times.txt","w");word_times=$fopen("word-times.txt","w");
        if(!fd || !outer_file || !app_file || !status_file || !received_file) $fatal(1,"fixture open");
        repeat(5) @(negedge clk);rst=0;
        while(frames<FRAMES) begin
            if(advance) begin
                chunks=0;llrs=0;
                if(!$feof(fd)) read_count=$fscanf(fd,"%d %h\n",chunks,llrs);
            end
            @(posedge clk);
            advance=chunks==0 || ir;
            if(chunks && ir) llr_count+=16*chunks;
            if(chunks && !ir) stalls+=1;
            if(dut.outer_fire) begin
                read_count=$fscanf(outer_file,"%h\n",expected);
                observed=dut.emit_aux?dut.aux_hard:dut.main_hard;
                if(read_count!=1 || observed!==expected)
                    $fatal(1,"received inner decisions word=%0d constituent=%0d xor=%h",outer_count/57,outer_count%57,observed^expected);
                if(outer_count%57==0) begin
                    if($fscanf(status_file,"%d\n",status)!=1 || dut.emitted_passes!==status[2:0])
                        $fatal(1,"iteration count at %0d got=%d want=%d",outer_count/57,dut.emitted_passes,status);
                    $fdisplay(word_times,"%0d %0d %0d %0d",outer_count/57,cycles,dut.emitted_passes,dut.emit_aux);
                    $fflush(word_times);
                end
                outer_count+=1;
            end
            if(decision) begin
                if({crc,seq,fec}!==3'b111) $fatal(1,"frame decision %0d flags=%b",decisions,{crc,seq,fec});
                decisions+=1;
            end
            if(ov) begin
                if(bytes==0) first_app=cycles;
                for(integer j=0;j<64;j=j+1) if(keep[j]) begin
                    read_byte=$fgetc(app_file);
                    if(read_byte<0 || data[8*j+:8]!==read_byte[7:0]) $fatal(1,"application byte %0d",bytes);
                    $fwrite(received_file,"%c",data[8*j+:8]);
                    bytes+=1;
                end
                if(last) begin
                    frames+=1;
                    $fdisplay(frame_times,"%0d %0d %0d",frames,cycles,bytes);
                    $fflush(frame_times);
                    if(frames==START_FRAME) begin start_tick=cycles;start_bytes=bytes;end
                    if(frames==END_FRAME) begin end_tick=cycles;end_bytes=bytes;end
                end
            end
            if(cycles!=0 && cycles%8192==0)
                $display("NEON_FULL_PROGRESS ticks=%0d llrs=%0d words=%0d frames=%0d",cycles,llr_count,outer_count/57,frames);
            cycles+=1;
            if(cycles>WORDS*1500+16000) $fatal(1,"watchdog ticks=%d llrs=%d groups=%d frames=%d",cycles,llr_count,outer_count,frames);
            @(negedge clk);
        end
        if(llr_count!=WORDS*65536 || outer_count!=WORDS*57 || bytes!=FRAMES*3524 || decisions!=FRAMES)
            $fatal(1,"incomplete census words=%d groups=%d app=%d decisions=%d",WORDS,outer_count,bytes,decisions);
        if(BALANCE_WORK && (dut.main_work!==0 || dut.aux_work!==0)) $fatal(1,"Outstanding work after retirement");
        $fclose(received_file);
        $display("NEON_FULL_PASS ticks=%0d llrs=%0d groups=%0d frames=%0d bytes=%0d stalls=%0d first_app=%0d interval_ticks=%0d interval_bytes=%0d",
            cycles,llr_count,outer_count,frames,bytes,stalls,first_app,end_tick-start_tick,end_bytes-start_bytes);
        $finish;
    end
endmodule

module tb_qc_full_outer_early;
    tb_qc_full #(.OUTER_EARLY(1)) test();
endmodule

module tb_qc_full_link;
    tb_qc_full #(.OUTER_EARLY(1),.LINK_BANKS(1)) test();
endmodule

module tb_qc_full_link_sixbit;
    tb_qc_full #(.OUTER_EARLY(1),.LINK_BANKS(1),.POSTERIOR_CAP(31)) test();
endmodule

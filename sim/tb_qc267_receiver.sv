`timescale 1ns/1ps
module tb_qc267_receiver;
    reg clk=0,rst=1,adaptive=0;always #1.6 clk=~clk;
    reg [4:0] chunks=0;reg [1791:0] llrs=0;wire ir,ov,last,decision,crc,seq,fec,fault;
    wire [511:0] payload;wire [63:0] keep;
    neon_qc267_receiver dut(clk,rst,adaptive,64'h100000000,chunks!=0,chunks,llrs,ir,
        ov,1'b1,payload,keep,last,decision,crc,seq,fec,fault);
    integer words,expected_frames,first_frame,last_frame,mode,f_cfg,f_in,f_tx,f_rx,f_pass,f_words,f_times;
    integer frames=0,bytes=0,tick=0,stalls=0,softs=0,groups=0,decisions=0,first_tick=0,final_input=0;
    integer begin_tick=0,begin_bytes=0,end_tick=0,end_bytes=0,accepted=0,seven=0,read_count,exp_pass,reference_byte;
    reg advance=1;
    initial begin
        f_cfg=$fopen("case.txt","r");f_in=$fopen("ingress.txt","r");f_tx=$fopen("app.bin","rb");
        f_rx=$fopen("received-app.bin","wb");f_pass=$fopen("passes.txt","r");
        f_words=$fopen("word-times.txt","w");f_times=$fopen("frame-times.txt","w");
        if(!f_cfg || !f_in || !f_tx || !f_rx || !f_pass || !f_words || !f_times) $fatal(1,"fixture open");
        if($fscanf(f_cfg,"%d %d %d %d %d",words,expected_frames,first_frame,last_frame,mode)!=5) $fatal(1,"case format");
        adaptive=mode!=0;
        #140;repeat(5) @(negedge clk);rst=0;
        while(frames<expected_frames) begin
            if(advance) begin
                chunks=0;llrs=0;
                if(!$feof(f_in)) read_count=$fscanf(f_in,"%d %h\n",chunks,llrs);
            end
            @(posedge clk);
            advance=chunks==0 || ir;
            if(chunks!=0 && ir) begin softs+=16*chunks;final_input=tick+1;end
            if(chunks!=0 && !ir) stalls+=1;
            if(fault===1'b1) $fatal(1,"local control fault at %0d",tick);
            if(dut.outer_fire) begin
                if(dut.emitted_tag!==groups/dut.SERVICE_BEATS || dut.emitted_group!==groups%dut.SERVICE_BEATS)
                    $fatal(1,"ordered outer group %0d got tag=%0d group=%0d",groups,dut.emitted_tag,dut.emitted_group);
                if(groups%dut.SERVICE_BEATS==0) begin
                    if($fscanf(f_pass,"%d\n",exp_pass)!=1 || dut.emitted_passes!==exp_pass[2:0])
                        $fatal(1,"real stop at word %0d got %0d expected %0d",groups/dut.SERVICE_BEATS,dut.emitted_passes,exp_pass);
                    if(dut.emitted_passes==7) seven+=1;
                    $fdisplay(f_words,"%0d %0d %0d",dut.emitted_tag,tick,dut.emitted_passes);$fflush(f_words);
                end
                groups+=1;
            end
            if(decision) begin
                if({crc,seq,fec}!==3'b111) $fatal(1,"frame %0d CRC/sequence/FEC=%b",decisions,{crc,seq,fec});
                decisions+=1;
            end
            if(ov) begin
                if(bytes==0) first_tick=tick;
                for(integer b=0;b<64;b=b+1) if(keep[b]) begin
                    reference_byte=$fgetc(f_tx);
                    if(reference_byte<0 || payload[8*b+:8]!==reference_byte[7:0])
                        $fatal(1,"application byte %0d observed %h expected %h",bytes,payload[8*b+:8],reference_byte[7:0]);
                    $fwrite(f_rx,"%c",payload[8*b+:8]);bytes+=1;
                end
                if(last) begin
                    frames+=1;$fdisplay(f_times,"%0d %0d %0d",frames,tick,bytes);$fflush(f_times);
                    if(frames==first_frame) begin begin_tick=tick;begin_bytes=bytes;end
                    if(frames==last_frame) begin end_tick=tick;end_bytes=bytes;end
                end
            end
            if(tick && tick%2048==0) $display("QC267_PROGRESS tick=%0d input=%0d groups=%0d frames=%0d",tick,softs,groups,frames);
            tick+=1;
            if(tick>words*450+16000) $fatal(1,"watchdog input=%0d groups=%0d frames=%0d",softs,groups,frames);
            @(negedge clk);
        end
        if(softs!=words*65536 || groups!=dut.SERVICE_BEATS*words || bytes!=3524*frames || decisions!=frames)
            $fatal(1,"incomplete counters input=%0d groups=%0d bytes=%0d decisions=%0d",softs,groups,bytes,decisions);
        if($fgetc(f_tx)!=-1) $fatal(1,"reference application remains");
        $fclose(f_rx);$fclose(f_times);$fclose(f_words);
        $display("QC267_COMPLETE ticks=%0d input_ticks=%0d first_app=%0d llrs=%0d groups=%0d service_beats_per_word=%0d frames=%0d bytes=%0d stalls=%0d seven=%0d window_cycles=%0d window_bytes=%0d",
            tick,final_input,first_tick,softs,groups,dut.SERVICE_BEATS,frames,bytes,stalls,seven,end_tick-begin_tick,end_bytes-begin_bytes);
        $finish;
    end
endmodule

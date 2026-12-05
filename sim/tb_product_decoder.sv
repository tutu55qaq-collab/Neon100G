`timescale 1ns/1ps
module tb_product_decoder #(parameter TAPERED=0);
    reg clk=0,rst=1,iv=0,ord=1;
    reg [1023:0] input_row,raw[0:255];
    reg [255:0] gold[0:255];
    wire ir,ov,last,ok,replayed; wire [2:0] rounds; wire [255:0] recovered;
    neon_product_decoder #(.TAPERED(TAPERED)) dut(clk,rst,iv,input_row,ir,ord,ov,last,recovered,ok,replayed,rounds);
    always #1.6 clk=~clk;
    integer f,capture,which,refvalid,refrounds,refreplay,referrors,sent,received,age;
    integer words=0,worst=0,four=0,replays=0,invalid=0,stalls=0,no_stall_four=0;
    reg held; reg [255:0] saved_out;
    initial begin
        f=$fopen("soft-words.txt","r"); if(!f) $fatal(1,"Missing codeword vectors");
        capture=$fopen("word-capture.txt","w"); if(!capture) $fatal(1,"Missing capture file");
        repeat(4) @(negedge clk); rst=0;
        while($fscanf(f,"%d %d %d %d %d\n",which,refvalid,refrounds,refreplay,referrors)==5) begin
            for(integer j=0;j<256;j=j+1)
                if($fscanf(f,"%h %h\n",raw[j],gold[j])!=2) $fatal(1,"Truncated word");
            sent=0; received=0; age=0; held=0;
            while(received<256) begin
                @(negedge clk);
                iv=sent<256; input_row=raw[sent&255]; ord=which==2 || (age%97!=41 && age%97!=42);
                @(posedge clk);
                if(iv && ir) sent+=1;
                if(held && (!ov || recovered!==saved_out)) $fatal(1,"Unstable stalled output");
                held=ov && !ord; if(held) begin saved_out=recovered; stalls+=1; end
                if(ov && ord) begin
                    if(recovered!==gold[received] || last!==(received==255) ||
                       rounds!==refrounds[2:0] || ok!==refvalid[0] || replayed!==refreplay[0])
                        $fatal(1,"Mismatch word=%d row=%d rounds=%d/%d ok=%b/%d replay=%b/%d",
                               which,received,rounds,refrounds,ok,refvalid,replayed,refreplay);
                    $fdisplay(capture,"%0d %0d %0d %064h",which,received,ok,recovered);
                    received+=1;
                end
                age+=1; if(age>130000) $fatal(1,"Decoder timeout");
            end
            iv=0; words+=1; if(age>worst) worst=age;
            if(refrounds==4) four+=1; if(refreplay) replays+=1; if(!refvalid) invalid+=1;
            if(which==2 && refrounds==4) no_stall_four=age;
            $display("WORD id=%0d cycles=%0d iterations=%0d valid=%0d channel_rectangle=%0d reference_bit_errors=%0d",
                     which,age,refrounds,refvalid,refreplay,referrors);
        end
        if(words!=5 || four<2 || replays==0 || invalid==0 || stalls==0) $fatal(1,"Incomplete coverage");
        $fclose(capture);
        $display("NEON_PRODUCT_WORD_PASS words=%0d checked_bits=%0d four_round_words=%0d replays=%0d rejected=%0d worst_clocks=%0d no_stall_four=%0d backpressure=%0d",
                 words,words*65536,four,replays,invalid,worst,no_stall_four,stalls); $finish;
    end
endmodule
module tb_product_decoder_taper; tb_product_decoder #(.TAPERED(1)) test(); endmodule

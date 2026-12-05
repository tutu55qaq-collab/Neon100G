`timescale 1ns/1ps
module tb_product_rx;
    reg clk=0,rst=1,iv=0,ord=1;
    reg [4:0] chunks=0;reg [1791:0] input_data;
    wire ir,ov,last,ok,again; wire [2:0] rounds; wire [255:0] bits_out;
    neon_product_rx dut(clk,rst,iv,chunks,input_data,ir,ord,ov,last,bits_out,ok,again,rounds);
    always #1.6 clk=~clk;
    reg [1023:0] inputs[0:1279];reg [255:0] gold[0:1279];
    integer valid_word[0:4],ref_rounds[0:4],ref_repair[0:4];
    integer f,capture,refcase,nerr,sent=0,got=0,ticks=0,stalled=0,ostall=0,burst=0;
    reg held=0;reg [255:0] saved;
    initial begin
        f=$fopen("soft-words.txt","r"); capture=$fopen("word-capture.txt","w");
        if(!f || !capture) $fatal(1,"Codeword fixture");
        for(integer w=0;w<5;w=w+1) begin
            if($fscanf(f,"%d %d %d %d %d\n",refcase,valid_word[w],ref_rounds[w],ref_repair[w],nerr)!=5 || refcase!=w)
                $fatal(1,"Word metadata");
            for(integer r=0;r<256;r=r+1)
                if($fscanf(f,"%h %h\n",inputs[w*256+r],gold[w*256+r])!=2) $fatal(1,"Truncated input");
        end
        repeat(4) @(negedge clk);rst=0;
        while(got<1280) begin
            @(negedge clk);
            ord=ticks%251!=64; iv=sent<20480;
            chunks=20480-sent>=26?26:20480-sent;
            input_data=0;
            for(integer i=0;i<26;i=i+1) if(i<chunks)
                input_data[64*i+:64]=inputs[(sent+i)/16][64*((sent+i)%16)+:64];
            @(posedge clk);
            if(iv && ir) begin sent+=chunks;if(chunks==26) burst+=1;end
            if(iv && !ir) stalled+=1;
            if(held && (!ov || bits_out!==saved)) $fatal(1,"Unstable output");
            held=ov && !ord;if(held) begin saved=bits_out;ostall+=1;end
            if(ov && ord) begin
                if(bits_out!==gold[got] || last!==((got%256)==255) || ok!==valid_word[got/256][0] ||
                   rounds!==ref_rounds[got/256][2:0] || again!==ref_repair[got/256][0]) $fatal(1,"Wrong decoded row %d",got);
                $fdisplay(capture,"%0d %0d %0d %064h",got/256,got%256,ok,bits_out);
                got+=1;
            end
            ticks+=1;if(ticks>560000) $fatal(1,"Word path timed out");
        end
        $fclose(capture);
        if(sent!=20480 || !stalled || !ostall) $fatal(1,"Inadequate stream coverage");
        $display("NEON_PRODUCT_WORD_PASS words=5 checked_bits=327680 accepted_chunks=%0d offered_104dp_beats_accepted=%0d input_backpressure=%0d output_backpressure=%0d ticks=%0d",
                 sent,burst,stalled,ostall,ticks);$finish;
    end
endmodule

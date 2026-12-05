`timescale 1ns/1ps
module tb_wp2_window #(parameter FOUR_ROUNDS=0);
    localparam WORDS=6,ROWS=WORDS*256,CHUNKS=ROWS*16;
    localparam [255:0] INFO={1'b0,{239{1'b1}},16'd0};
    reg clk=0,rst=1,iv=0,ord=1;
    reg [4:0] chunks=0;reg [1791:0] data;
    wire ir,ov,last,ok,again;wire [2:0] rounds;wire [255:0] hard;
    neon_product_rx #(.SPAN(2)) dut(clk,rst,iv,chunks,data,ir,ord,ov,last,hard,ok,again,rounds);
    always #1.6 clk=~clk;
    reg [1023:0] inputs[0:ROWS-1];reg [255:0] expected[0:ROWS-1];
    integer flags[0:WORDS-1],iters[0:WORDS-1];
    integer f,capture,sent=0,got=0,ticks=0,ibp=0,obp=0,accepted=0;
    reg held=0;reg [260:0] saved;
    initial begin
        f=$fopen("window-input.txt","r");capture=$fopen("window-capture.txt","w");
        if(!f || !capture) $fatal(1,"Window file");
        for(integer w=0;w<WORDS;w=w+1) begin
            if($fscanf(f,"%d %d\n",flags[w],iters[w])!=2) $fatal(1,"Word metadata");
            for(integer r=0;r<256;r=r+1)
                if($fscanf(f,"%h %h\n",inputs[256*w+r],expected[256*w+r])!=2) $fatal(1,"Missing row");
        end
        repeat(4) @(negedge clk);rst=0;
        while(got<ROWS) begin
            @(negedge clk);iv=sent<CHUNKS;chunks=CHUNKS-sent<26?CHUNKS-sent:26;ord=FOUR_ROUNDS || ticks%43!=7;data=0;
            for(integer j=0;j<26;j=j+1) if(j<chunks) data[64*j+:64]=inputs[(sent+j)/16][64*((sent+j)%16)+:64];
            @(posedge clk);
            if(iv && ir) sent+=chunks;if(iv && !ir) ibp+=1;
            if(held && (!ov || {last,ok,rounds,hard}!==saved)) $fatal(1,"Unstable decoder output");
            held=ov && !ord;
            if(held) begin saved={last,ok,rounds,hard};obp+=1;end
            if(ov && ord) begin
                if(ok!==flags[got/256][0] || rounds!==iters[got/256][2:0] || last!==(got%256==255))
                    $fatal(1,"Window status at row %d",got);
                if(FOUR_ROUNDS && (!ok || rounds!=4 || !again)) $fatal(1,"Missing worst-case decode");
                if(got%256>=16 && got%256<255 && (hard&INFO)!==expected[got])
                    $fatal(1,"Window information at row %d",got);
                if(last) accepted+=ok;
                $fdisplay(capture,"%0d %0d %064h",got,ok,hard);got+=1;
            end
            ticks+=1;if(ticks>700000) $fatal(1,"Window timeout");
        end
        $fclose(capture);
        if(sent!=CHUNKS || (!FOUR_ROUNDS && (!ibp || !obp)) || (FOUR_ROUNDS && obp!=0)) $fatal(1,"Stream coverage");
        $display("NEON_WINDOW_PASS words=%0d accepted=%0d captured_code_bits=%0d checked_info_bits=%0d input_backpressure=%0d output_backpressure=%0d ticks=%0d",WORDS,accepted,WORDS*65536,WORDS*57121,ibp,obp,ticks);
        $finish;
    end
endmodule
module tb_wp2_four_round_stream;tb_wp2_window #(.FOUR_ROUNDS(1)) test();endmodule

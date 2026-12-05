`timescale 1ns/1ps
module tb_span_product #(parameter SPAN=1);
    reg clk=0,rst=1,iv=0;reg [1023:0] llr,raw[0:255];reg [255:0] gold[0:255];
    wire ir,ov,last,ok,rectangle;wire [2:0] rounds;wire [255:0] hard;
    neon_product_decoder #(.SPAN(SPAN)) dut(clk,rst,iv,llr,ir,1'b1,ov,last,hard,ok,rectangle,rounds);
    always #1.6 clk=~clk;
    integer f,w=0,declared,expected,sent,got,ticks,max_ticks=0,accepted=0;
    initial begin
        f=$fopen("natural-words.txt","r");if(!f) $fatal(1,"Missing capture");
        repeat(3) @(negedge clk);rst=0;
        while($fscanf(f,"%d %d\n",declared,expected)==2) begin
            for(integer i=0;i<256;i=i+1)
                if($fscanf(f,"%h %h\n",raw[i],gold[i])!=2) $fatal(1,"Truncated capture");
            sent=0;got=0;ticks=0;
            while(got<256) begin
                @(negedge clk);iv=sent<256;llr=raw[sent%256];
                @(posedge clk);if(iv && ir) sent+=1;
                if(ov) begin
                    if(ok!==expected[0] || dut.span_applied!==expected[0] || rectangle || rounds!=4 ||
                       last!== (got==255) || hard!==gold[got]) $fatal(1,"Natural word %d row %d",w,got);
                    got+=1;
                end
                ticks+=1;if(ticks>111000) $fatal(1,"Natural word timeout");
            end
            iv=0;if(ticks>max_ticks) max_ticks=ticks; w+=1;accepted+=expected;
        end
        $display("NEON_SPAN_WORD_PASS words=%0d checked_bits=%0d span_accepted=%0d worst_cycles=%0d",w,w*65536,accepted,max_ticks);
        $finish;
    end
endmodule
module tb_span_product_pipe;tb_span_product #(.SPAN(2)) test();endmodule
module tb_span_product_local;tb_span_product #(.SPAN(3)) test();endmodule

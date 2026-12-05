`timescale 1ns/1ps
module tb_top4_component #(parameter WEAK=6);
    reg clk=0,rst=1,iv=0;always #1.6 clk=~clk;
    reg [1023:0] llr;reg [255:0] input_signs;
    reg [7:0] start;reg [1:0] iter;
    wire ov,correctable;wire [1023:0] ext;wire [255:0] hard;
    if(WEAK==0) begin
        neon_tpc_hard_component dut(clk,rst,iv,input_signs,ov,hard,correctable);
        assign ext=0;
    end else begin
        neon_top4_component #(.WEAK(WEAK)) dut(clk,rst,iv,llr,start,iter,ov,hard,ext);
        assign correctable=1;
    end
    reg [1023:0] expect_ext[0:767];reg [255:0] expect_hard[0:767];reg expect_ok[0:767];
    integer f,sent=0,got=0,ticks=0,ok,run_count=0,longest=0;
    reg [1023:0] row_ext;reg [255:0] row_hard;
    task automatic sample;
        begin
            @(posedge clk);#0.1;
            if(ov) begin
                if(got>=sent || hard!==expect_hard[got] || ext!==expect_ext[got] || correctable!==expect_ok[got])
                    $fatal(1,"Width %0d component %0d disagrees with independent sparse-list model",WEAK,got);
                got+=1;
            end
            ticks+=1;if(ticks>1100) $fatal(1,"Component timeout");@(negedge clk);
        end
    endtask
    initial begin
        f=$fopen("components.txt","r");if(!f) $fatal(1,"Missing vectors");
        repeat(4) @(negedge clk);rst=0;
        while($fscanf(f,"%d %d %h %h %h %h %d\n",start,iter,llr,input_signs,row_hard,row_ext,ok)==7) begin
            expect_hard[sent]=row_hard;expect_ext[sent]=row_ext;expect_ok[sent]=ok[0];sent+=1;
            iv=1;run_count+=1;if(run_count>longest) longest=run_count;sample();
            if(sent%53==0) begin iv=0;run_count=0;sample();end
        end
        iv=0;while(got<sent) sample();
        if(got!=768 || longest!=53) $fatal(1,"Incomplete pruned component test");
        $display("NEON_TOP4_PASS width=%0d components=%0d checked_hard_bits=%0d consecutive=%0d",WEAK,got,256*got,longest);$finish;
    end
endmodule
module tb_top4_6;tb_top4_component #(.WEAK(6)) test();endmodule
module tb_top4_5;tb_top4_component #(.WEAK(5)) test();endmodule
module tb_top4_4;tb_top4_component #(.WEAK(4)) test();endmodule
module tb_top4_0;tb_top4_component #(.WEAK(0)) test();endmodule

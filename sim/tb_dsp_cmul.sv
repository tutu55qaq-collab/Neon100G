`timescale 1ns/1ps
module tb_dsp_cmul;
    logic clk=0;
    always #1.6 clk=~clk;
    logic signed [11:0] ar,ai,br,bi;
    wire signed [24:0] pr,pi;
    integer er[0:4], ei[0:4], seed=32'h457dbb13;
    neon_dsp_cmul dut(clk,ar,ai,br,bi,pr,pi);
    initial begin
        repeat(35) @(negedge clk);
        for(integer i=0;i<8196;i=i+1) begin
            @(negedge clk);
            ar=$random(seed); ai=$random(seed); br=$random(seed); bi=$random(seed);
            if(i<16) begin
                ar=i[0]?-2048:2047; ai=i[1]?-2048:2047;
                br=i[2]?-2048:2047; bi=i[3]?-2048:2047;
            end
            for(integer j=4;j>0;j=j-1) begin er[j]=er[j-1]; ei[j]=ei[j-1]; end
            er[0]=ar*br-ai*bi; ei[0]=ar*bi+ai*br;
            @(posedge clk); #0.1;
            if(i>=4 && ($signed(pr)!==er[4] || $signed(pi)!==ei[4]))
                $fatal(1,"CMUL i=%0d got %d,%d ref %d,%d",i,pr,pi,er[4],ei[4]);
        end
        $display("NEON_HARD_CMUL_PASS products=8192");
        $finish;
    end
endmodule

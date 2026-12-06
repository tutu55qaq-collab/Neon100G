`timescale 1ns/1ps
module tb_qc267_syndrome;
    reg clk=0,rst=1,start=0,valid=0;always #1.6 clk=~clk;
    reg [8191:0] signs=0;wire finished,nonzero;
    neon_qc267_syndrome dut(clk,rst,start,valid,signs,finished,nonzero);
    integer fi,fo,read_count,phases=0,words=0;reg [927:0] expected;reg any_bad;
    initial begin
        fi=$fopen("slices.hex","r");fo=$fopen("syndromes.hex","r");
        if(!fi || !fo) $fatal(1,"syndrome fixture");
        repeat(3) @(negedge clk);rst=0;
        for(integer w=0;w<5;w=w+1) begin
            start=1;valid=0;any_bad=0;@(negedge clk);start=0;
            for(integer i=0;i<18;i=i+1) begin
                valid=i<15;
                if(valid && $fscanf(fi,"%h\n",signs)!=1) $fatal(1,"sample slice");
                @(posedge clk);#0.3;
                if(dut.valid_b) begin
                    if($fscanf(fo,"%h\n",expected)!=1 || dut.all_checks!==expected)
                        $fatal(1,"lifted syndrome word=%0d group=%0d xor=%h",w,phases%8,dut.all_checks^expected);
                    any_bad=any_bad || (|expected);phases+=1;
                end
                if(finished) begin
                    if(nonzero!==any_bad) $fatal(1,"final QC syndrome");words+=1;
                end
                @(negedge clk);
            end
        end
        if(words!=5 || phases!=40) $fatal(1,"incomplete syndrome census");
        $display("QC267_SYNDROME_PASS words=5 phases=40 checked_bits=37120");$finish;
    end
endmodule

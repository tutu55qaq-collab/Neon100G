`timescale 1ns/1ps
module tb_qc267_column_probe;
    reg clk=0,rst=1,iv=0;always #1.6 clk=!clk;
    reg [5:0] quad;reg [3:0] slot;reg [1023:0] data;
    reg [1023:0] stimulus[0:40*57-1];reg expected[0:39];
    wire valid,clean;wire [3:0] result_slot;
    neon_qc267_column_probe dut(clk,rst,iv,quad,slot,data,valid,result_slot,clean);
    integer sent=0,got=0,ticks=0;
    initial begin
        $readmemh("probe.hex",stimulus);$readmemh("expected.mem",expected);
        repeat(5) @(negedge clk);rst=0;
        while(got<40) begin
            iv=sent<40*57 && (ticks<500 || ticks%11!=0);quad=sent%57;slot=sent/57;data=iv?stimulus[sent]:0;
            @(posedge clk);
            if(valid) begin
                if(result_slot!==got%16 || clean!==expected[got]) $fatal(1,"Probe word=%0d slot=%d clean=%b expected=%b",got,result_slot,clean,expected[got]);
                got+=1;
            end
            if(iv) sent+=1;
            ticks+=1;if(ticks>3500) $fatal(1,"Probe stalled");
            @(negedge clk);
        end
        $display("QC267_COLUMN_PROBE_PASS words=%0d",got);$finish;
    end
endmodule

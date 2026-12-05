`timescale 1ns/1ps
module tb_qc_scan_syndrome16;
    reg clk=0,rst=1,start=0,sample_valid=0;always #1.6 clk=~clk;
    reg [4095:0] signs=0;
    wire phase_valid,finished,nonzero;wire [3:0] phase;wire [463:0] checks;
    neon_qc_scan_syndrome16 dut(clk,rst,start,sample_valid,signs,phase_valid,phase,checks,finished,nonzero);
    integer samples,wanted,words,sent=0,received=0,phases=0;
    reg [463:0] expected;reg accumulated=0;
    always @(negedge clk) if(!rst && phase_valid) begin
        if($fscanf(wanted,"%h\n",expected)!=1 || phase!==phases[3:0] || checks!==expected)
            $fatal(1,"syndrome differs at word %0d phase %0d",received,phases);
        accumulated=accumulated || (|expected);
        if(finished!==(phases==15)) $fatal(1,"phase completion");
        if(finished) begin
            if(nonzero!==accumulated) $fatal(1,"word syndrome");
            received=received+1;phases=0;accumulated=0;
        end else phases=phases+1;
    end
    initial begin
        samples=$fopen("groups.hex","r");wanted=$fopen("expected.hex","r");
        if($fscanf(samples,"%d\n",words)!=1) $fatal(1,"population");
        repeat(3) @(negedge clk);rst=0;
        for(integer w=0;w<words;w=w+1) begin
            start=1;@(negedge clk);start=0;
            for(integer k=0;k<31;k=k+1) begin
                if((k+3*w)%9==4) begin sample_valid=0;repeat(2) @(negedge clk);end
                if($fscanf(samples,"%h\n",signs)!=1) $fatal(1,"missing hard group");
                sample_valid=1;sent=sent+1;@(negedge clk);
            end
            sample_valid=0;wait(received==w+1);@(negedge clk);
        end
        $display("NEON_SCAN_CHECK_PASS words=%0d comparisons=%0d groups=%0d",received,received*7424,sent);$finish;
    end
    initial begin repeat(6000) @(posedge clk);$fatal(1,"scan watchdog");end
endmodule

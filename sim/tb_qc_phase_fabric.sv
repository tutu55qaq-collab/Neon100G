`timescale 1ns/1ps
`include "rtl/qc_phase_config.svh"
module tb_qc_phase_fabric;
    reg clk=0;always #1.6 clk=~clk;
    reg [4:0] phase=28;reg [3:0] visit_number=0;
    reg [`QC_PHASE_WIDTH-1:0] write_values,expected,mask;
    wire [`QC_PHASE_WIDTH-1:0] read_values;
    neon_qc_phase_fabric dut(clk,phase,visit_number,write_values,read_values);
    integer sf,ef,mf;
    initial begin
        sf=$fopen("write.hex","r");ef=$fopen("read.hex","r");mf=$fopen("mask.hex","r");
        for(integer t=0;t<28*36;t=t+1) begin
            @(negedge clk);phase=t%28;visit_number=t/28;
            if($fscanf(sf,"%h\n",write_values)!=1 || $fscanf(ef,"%h\n",expected)!=1 ||
               $fscanf(mf,"%h\n",mask)!=1) $fatal(1,"missing port fixture");
            @(posedge clk);#0.1;
            if(((read_values^expected)&mask)!==0) $fatal(1,"physical port data mismatch at %d",t);
        end
        $display("NEON_PHASE_PORTS_PASS clocks=1008 ports=%0d",`QC_PHASE_PORTS);$finish;
    end
endmodule

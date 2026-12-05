`timescale 1ns/1ps
`include "rtl/qc_select_config.svh"
module tb_qc_phase_endpoints;
    reg clk=0; always #1.6 clk=~clk;
    reg [4:0] phase=28;
    reg [`QC_SEL_IW-1:0] producer=0;
    reg [`QC_SEL_IR-1:0] ram_q=0;
    wire [`QC_SEL_OW-1:0] store; reg [`QC_SEL_OW-1:0] wanted_store;
    wire [`QC_SEL_OR-1:0] consume; reg [`QC_SEL_OR-1:0] wanted_consume;
    neon_qc_phase_endpoints dut(clk,phase,producer,ram_q,store,consume);
    integer source;
    initial begin
        source=$fopen("vectors.hex","r");
        for(integer tick=0;tick<84;tick=tick+1) begin
            @(negedge clk);phase=tick%28;
            if($fscanf(source,"%h %h %h %h\n",producer,ram_q,wanted_store,wanted_consume)!=4) $fatal(1,"missing vector");
            #0.2;
            if(store!==wanted_store || consume!==wanted_consume) $fatal(1,"endpoint mismatch at %0d",tick);
        end
        $display("NEON_QC_SELECTOR_PASS clocks=84");$finish;
    end
endmodule

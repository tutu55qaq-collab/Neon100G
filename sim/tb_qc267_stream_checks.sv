`timescale 1ns/1ps
module tb_qc267_stream_checks;
    reg clk=0;always #1.6 clk=~clk;
    reg [6:0] phase;reg [7742:0] signs;wire [347:0] checks;
    reg [347:0] enabled,expected;
    neon_qc267_stream_checks dut(clk,phase,signs,checks);
    integer fd,count=0,tick=0;
    initial begin
        fd=$fopen("stream.hex","r");
        if(!fd) $fatal(1,"missing inputs");
        @(negedge clk);
        while($fscanf(fd,"%h %h %h\n",signs,enabled,expected)==3) begin
            phase=tick%84;#0.2;
            if((checks & enabled)!==expected)
                $fatal(1,"streaming syndrome failed tick=%0d actual=%h expected=%h mask=%h",tick,checks,expected,enabled);
            count+=$countones(enabled);tick+=1;@(negedge clk);
        end
        $display("QC267_STREAM_PASS bits=%0d ticks=%0d",count,tick);$finish;
    end
endmodule

`timescale 1ns/1ps
module tb_qc_recycling_control;
    reg clk=0;always #1.6 clk=~clk;
    reg rst=1,advance=0;reg [143:0] data,expected;reg [7:0] valid;
    wire [143:0] prior;
    neon_qc_recycling_control dut(clk,rst,advance,data,prior);
    integer f,ticks=0,reads=0,stops=0,resets=0;
    initial begin
        f=$fopen("control.hex","r");#140;@(negedge clk);
        while($fscanf(f,"%h %h %h %h %h\n",rst,advance,data,valid,expected)==5) begin
            @(posedge clk);#0.4;
            for(integer k=0;k<8;k=k+1) if(valid[k]) begin
                if(prior[18*k+:18]!==expected[18*k+:18])
                    $fatal(1,"recycling bank or internal address mismatch clock=%0d stream=%0d got=%h expected=%h",
                        ticks,k,prior[18*k+:18],expected[18*k+:18]);
                reads=reads+1;
            end
            ticks=ticks+1;if(!advance && !rst) stops=stops+1;if(rst) resets=resets+1;
            @(negedge clk);
        end
        $display("NEON_RECYCLE_CONTROL_PASS clocks=%0d reads=%0d pauses=%0d resets=%0d",ticks,reads,stops,resets);
        $finish;
    end
endmodule

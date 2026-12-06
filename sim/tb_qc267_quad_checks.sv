`timescale 1ns/1ps
module tb_qc267_quad_checks;
    reg clk=0;always #1.6 clk=!clk;
    reg [6:0] phase=0;reg [7742:0] signs=0;wire [347:0] actual;wire enable;
    neon_qc267_quad_checks dut(clk,phase,signs,actual,enable);
    integer f,active,fields,t=0,count=0;reg [347:0] expected;
    initial begin
        f=$fopen("quad.hex","r");
        while(!$feof(f)) begin
            @(negedge clk);fields=$fscanf(f,"%h %d %h",signs,active,expected);
            if(fields==3) begin
                phase=t%84;@(posedge clk);
                if(active) begin
                    if(!enable || actual!==expected) $fatal(1,"Four-lift parity at %0d got %h expected %h",t,actual,expected);
                    count+=348;
                end
                t+=1;
            end
        end
        if(count!=178176) $fatal(1,"Incomplete coverage");
        $display("QC267_QUAD_CHECKS_PASS bits=%0d",count);$finish;
    end
endmodule

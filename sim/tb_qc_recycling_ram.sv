`timescale 1ns/1ps
module tb_qc_recycling_ram;
    reg clk=0,enable=0;always #1.6 clk=~clk;
    reg [9:0] a,b;reg [17:0] da,db,ea,eb;reg va,vb;wire [17:0] qa,qb;
    neon_qc_recycling_ram dut(clk,enable,a,b,da,db,qa,qb);
    integer fd,ticks=0,count=0;
    initial begin
        fd=$fopen("transfers.hex","r");#140;@(negedge clk);enable=1;
        while($fscanf(fd,"%h %h %h %h %h %h %h %h\n",a,da,va,ea,b,db,vb,eb)==8) begin
            if(a==b) $fatal(1,"two writes to one address");
            @(posedge clk);#0.4;
            if((va && qa!==ea) || (vb && qb!==eb)) $fatal(1,"incorrect previous posterior %0d",ticks);
            count=count+va+vb;ticks=ticks+1;@(negedge clk);
        end
        if(ticks!=4096) $fatal(1,"short fixture");
        $display("NEON_RECYCLE_PASS clocks=%0d reads=%0d",ticks,count);$finish;
    end
endmodule

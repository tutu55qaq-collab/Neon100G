`timescale 1ns/1ps
module tb_qc267_sixth_store;
    reg clk=0,rst=1;always #1.6 clk=!clk;
    reg [6:0] phase;reg [3:0] visit_no;reg [7742:0] pins;
    reg [47:0] sixth=0;reg [239:0] tickets=0;
    wire [1739:0] writes;wire [2:0] outer_zero;
    neon_qc267_capture capture(clk,rst,phase,visit_no,pins,tickets,1'b0,2'b0,4'b0,7'b0,,,sixth,writes);
    neon_qc267_probe_link probe(clk,rst,phase,visit_no,sixth,writes,outer_zero);
    integer f,n,t,checks=0,valid_count=0;reg [62:0] grant;reg [2:0] mask,expected;
    initial begin
        f=$fopen("sixth.hex","r");repeat(4) @(negedge clk);rst=0;
        for(t=0; t<1428; t=t+1) begin
            phase=t%84;visit_no=(t/84)%16;
            n=$fscanf(f,"%h %h %h %h",pins,grant,mask,expected);
            if(n!=4) $fatal(1,"Missing final pin sample at %0d",t);
            if(phase==0) for(integer j=0;j<3;j=j+1) begin
                sixth[3*visit_no+j]=grant[j] && grant[54+3*j+:3]==6;
                tickets[15*visit_no+j]=grant[j];tickets[15*visit_no+3+4*j+:4]=visit_no;
            end
            @(posedge clk);
            if(probe.valid) valid_count+=1;
            if(mask!=0) begin
                if((outer_zero & mask)!==expected) $fatal(1,"Late or wrong BCH verdict tick=%0d got=%b mask=%b expected=%b",t,outer_zero,mask,expected);
                checks+=1;
            end
            @(negedge clk);
        end
        if(checks!=8 || valid_count!=8) $fatal(1,"Unused BCH verdict %0d/%0d",checks,valid_count);
        $display("QC267_SIXTH_STORE_PASS decisions=%0d",checks);$finish;
    end
endmodule

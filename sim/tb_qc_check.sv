`timescale 1ns/1ps
module tb_qc_check;
    reg clk=0,rst=1,iv=0,full;always #1.6 clk=~clk;
    reg [202:0] post;reg [39:0] old;
    wire ov;wire [202:0] updated;wire [39:0] state;
    neon_qc_min_sum_lane dut(clk,rst,iv,full,post,old,ov,updated,state);
    reg [202:0] want_p[0:15],pv;reg [39:0] want_s[0:15],sv;
    integer fd,sent=0,got=0,ticks=0;
    task automatic sample;
        begin
            @(posedge clk);#0.1;
            if(ov) begin
                if(got>=sent || updated!==want_p[got%16] || state!==want_s[got%16])
                    $fatal(1,"QC lifted check mismatch %0d, state=%h expected %h",got,state,want_s[got%16]);
                got+=1;
            end
            ticks+=1;@(negedge clk);
        end
    endtask
    initial begin
        fd=$fopen("checks.txt","r");if(!fd) $fatal(1,"Missing QC traces");
        repeat(4) @(negedge clk);rst=0;
        while($fscanf(fd,"%d %h %h %h %h\n",full,post,old,pv,sv)==5) begin
            iv=1;want_p[sent%16]=pv;want_s[sent%16]=sv;sent+=1;sample();
            if(sent%131==0) begin iv=0;sample();end
        end
        iv=0;while(got<sent && ticks<sent*2+30) sample();
        if(got!=sent || got<4096) $fatal(1,"Short QC trace");
        $display("NEON_QC_CHECK_PASS checks=%0d ticks=%0d",got,ticks);$finish;
    end
endmodule

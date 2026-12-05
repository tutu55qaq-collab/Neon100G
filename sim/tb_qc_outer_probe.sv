`timescale 1ns/1ps
module tb_qc_outer_probe;
    reg clk=0,rst=1,iv=0,last=0;always #1.6 clk=~clk;
    reg [1022:0] hard;wire ov,ol,bad;
    neon_qc_outer_probe dut(clk,rst,iv,last,hard,ov,ol,bad);
    integer fd,sendn=0,recvn=0,t=0,mismatches=0,nonzero_words=0;
    reg expect_bad[0:14534],accum=0,b;
    initial begin
        fd=$fopen("probes.txt","r");if(!fd) $fatal(1,"no probes");
        repeat(4) @(negedge clk);rst=0;
        while(recvn<14535) begin
            iv=sendn<14535 && t%17!=3 && t%41!=8;
            if(iv) begin
                if($fscanf(fd,"%h %b\n",hard,b)!=2) $fatal(1,"short input");
                last=sendn%57==56;expect_bad[sendn]=b;sendn+=1;
            end
            @(posedge clk);
            if(ov) begin
                if(bad!==expect_bad[recvn] || ol!==(recvn%57==56))
                    $fatal(1,"outer probe %0d",recvn);
                accum|=bad;
                if(ol) begin nonzero_words+=accum;accum=0;end
                recvn+=1;
            end
            t+=1;@(negedge clk);
        end
        $display("NEON_OUTER_PROBE_PASS constituents=%0d nonzero_words=%0d ticks=%0d",recvn,nonzero_words,t);
        $finish;
    end
endmodule

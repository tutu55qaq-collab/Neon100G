`timescale 1ns/1ps
module tb_qc267_ingress_pairs;
    reg clk=0,rst=1;always #1.6 clk=!clk;
    reg iv,ready;reg [4:0] chunks;reg [1791:0] data;wire ir,ov,fault;
    wire [2047:0] pair_data;
    neon_qc267_ingress_pairs dut(clk,rst,iv,chunks,data,ir,ov,ready,pair_data,fault);
    function automatic [63:0] sample(input int i);
        sample={32'hac01c1c3^(32'h7320177b*i),32'h59e73323+(32'h7f4a7c15*i)};
    endfunction
    localparam TOTAL=37*4096;
    integer put=0,got=0,t=0,n,blocked=0,stalled=0;reg advance=1,held=0;reg [2047:0] previous;
    initial begin
        #140; repeat(5) @(negedge clk);rst=0;
        while(got<TOTAL && t<30000) begin
            if(advance) begin
                n=(t%17==2)?0:(t%5==0?28:25);
                chunks=put+n>TOTAL ? TOTAL-put : n;iv=chunks!=0;
                for(integer b=0;b<28;b+=1) data[64*b+:64]=sample(put+b);
            end
            ready=(t<700 || t>=4300) && t%13!=4;
            @(posedge clk);
            if(fault) $fatal(1,"ring accounting at %0d",t);
            if(held && (!ov || previous!==pair_data)) $fatal(1,"unstable held output at %0d",t);
            advance=!iv || ir;
            if(iv && ir)put+=chunks;else if(iv)blocked+=1;
            if(ov && ready) begin
                for(integer b=0;b<32;b+=1) if(pair_data[64*b+:64]!==sample(got+b))
                    $fatal(1,"ring read chunk %0d at %0d got %h expected %h",got+b,t,pair_data[64*b+:64],sample(got+b));
                got+=32;
            end
            held=ov && !ready;previous=pair_data;if(held)stalled+=1;
            t+=1;@(negedge clk);
        end
        if(put!=TOTAL || got!=TOTAL || !blocked || stalled<3600) $fatal(1,"coverage %d %d %d %d",put,got,blocked,stalled);
        $display("QC267_INGRESS_PAIRS_PASS chunks=%0d ticks=%0d backpressure=%0d held=%0d",got,t,blocked,stalled);$finish;
    end
endmodule

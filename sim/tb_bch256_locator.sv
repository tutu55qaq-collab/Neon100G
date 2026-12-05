`timescale 1ns/1ps
module tb_bch256_locator;
    reg clk=0,rst=1,iv=0;
    always #1.6 clk=~clk;
    reg [16:0] channel=0;
    wire ov;
    wire [1:0] status;
    wire [7:0] first,second;
    neon_bch256_locator dut(clk,rst,iv,channel[7:0],channel[15:8],channel[16],ov,status,first,second);
    reg [17:0] gold[0:131071];
    integer sent=0,received=0,counts[0:3];
    reg [3:0] history=0;
    reg [17:0] refword;
    initial begin
        $readmemh("syndromes.mem",gold);
        for(integer k=0;k<4;k=k+1) counts[k]=0;
        repeat(3) @(negedge clk);
        while(received<131072) begin
            @(negedge clk); rst=0; iv=(sent<131072); channel=sent;
            @(posedge clk); #0.1; history={history[2:0],iv};
            if(ov!==history[3]) $fatal(1,"Locator latency");
            if(iv) sent+=1;
            if(ov) begin
                refword=gold[received];
                if(status!==refword[17:16]) $fatal(1,"Bad correction count at syndrome %h",received);
                if(status==2 && first!==refword[15:8]) $fatal(1,"Wrong single root %h",received);
                if(status==3 && {first,second}!==refword[15:0] && {second,first}!==refword[15:0])
                    $fatal(1,"Wrong double root at %h",received);
                counts[status]+=1; received+=1;
            end
        end
        if(counts[1]!=1 || counts[2]!=256 || counts[3]!=32640) $fatal(1,"Incomplete sphere");
        $display("NEON_BCH256_PASS checked=%0d invalid=%0d clean=%0d single=%0d pair=%0d",
                 received,counts[0],counts[1],counts[2],counts[3]);
        $finish;
    end
endmodule

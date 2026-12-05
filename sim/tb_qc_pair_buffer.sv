`timescale 1ns/1ps
module tb_qc_pair_buffer;
    reg clk=0,rst=1,ready=0,iv=0;always #1.6 clk=~clk;
    reg [4:0] n=0;reg [1663:0] data=0;wire ir,ov;wire [2047:0] pair_data;
    neon_qc_pair_buffer dut(clk,rst,iv,n,data,ir,ov,ready,pair_data);
    function automatic [63:0] token(input integer id);
        token={32'hca77306f^id,32'h9ce227d1*id};
    endfunction
    integer wrote=0,read=0,t=0,both=0,stalled=0;reg advance=1,held=0;reg [2047:0] old;
    initial begin
        repeat(5) @(negedge clk);rst=0;
        while(read<131072) begin
            if(advance) begin
                n=(17*t+11)%27;if(wrote+n>131072) n=131072-wrote;
                iv=n!=0;for(integer k=0;k<26;k=k+1) data[64*k+:64]=token(wrote+k);
            end
            ready=(t%109)<86 && (t%1024>122 || t>12500);
            @(posedge clk);
            if(held && (!ov || pair_data!==old)) $fatal(1,"changed stalled pair");
            if(ov && ready) begin
                for(integer k=0;k<32;k=k+1) if(pair_data[64*k+:64]!==token(read+k)) $fatal(1,"chunk %0d",read+k);
                read+=32;
            end
            if(iv && ir) wrote+=n;
            if(iv && !ir) stalled++;
            if(iv && ir && ov && ready) both++;
            advance=!iv || ir;held=ov && !ready;old=pair_data;
            if(wrote-read!=dut.left+(iv && ir?n:0)) $fatal(1,"occupancy mismatch");
            t++;if(t>30000) $fatal(1,"watchdog");@(negedge clk);
        end
        if(wrote!=read || both<1000 || stalled<100) $fatal(1,"insufficient coverage");
        $display("NEON_PAIR_PASS chunks=%0d pairs=%0d simultaneous=%0d stalled=%0d",read,read/32,both,stalled);$finish;
    end
endmodule

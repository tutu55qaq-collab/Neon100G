`timescale 1ns/1ps
module tb_qc267_byte_syndromes;
    reg clk=0,rst=1,take=0;always #1.6 clk=!clk;
    reg [6:0] tick;reg [3:0] slot;reg [455:0] data;
    wire v;wire [5:0] g;wire [3:0] owner;wire [9:0] s1,s3;
    neon_qc267_byte_syndromes dut(clk,rst,take,tick,slot,data,v,g,owner,s1,s3);
    reg [455:0] inputs[0:4479];reg [19:0] reference[0:1994];reg [31:0] rng=32'h28570723;
    integer sent=0,seen=0,timeouts=0;
    initial begin
        $readmemh("pieces.hex",inputs);$readmemh("syndromes.hex",reference);
        repeat(4) @(negedge clk);rst=0;
        while(seen<1995) begin
            take=sent<4480 && rng[2:0]!=0;tick=sent%128;slot=(sent/128)%16;
            data=sent<4480 ? inputs[sent] : 0;
            rng={rng[30:0],rng[31]^rng[21]^rng[1]^rng[0]};
            @(posedge clk);
            if(take) sent+=1;
            if(v) begin
                if(g!==seen%57 || owner!==(seen/57)%16 || {s1,s3}!==reference[seen])
                    $fatal(1,"BCH syndrome n=%0d got=%h expected=%h",seen,{s1,s3},reference[seen]);
                seen+=1;
            end
            timeouts+=1;if(timeouts>12000) $fatal(1,"no complete GF results");
            @(negedge clk);
        end
        $display("QC267_BYTE_SYNDROMES_PASS constituents=%0d",seen);$finish;
    end
endmodule

`timescale 1ns/1ps
module tb_bch256_component;
    reg clk=0,rst=1,valid=0;
    always #1.6 clk=~clk;
    reg [255:0] received=0;
    wire ov;
    wire [1:0] status;
    wire [255:0] corrected;
    neon_bch256_component dut(clk,rst,valid,received,ov,status,corrected);
    reg [257:0] pending[0:7],expected;
    reg [6:0] history=0;
    integer f,fields,issued=0,seen=0,tick=0,kind;
    reg [255:0] gold,raw;
    reg eof=0;
    initial begin
        f=$fopen("components.txt","r");
        if(!f) $fatal(1,"Missing independent component words");
        repeat(3) @(negedge clk);
        while(!eof || seen<issued) begin
            @(negedge clk); rst=0; valid=0;
            if(!eof && tick%53!=7) begin
                fields=$fscanf(f,"%d %h %h",kind,raw,gold);
                if(fields==3) begin
                    valid=1; received=raw; pending[issued%8]={kind[1:0],gold}; issued+=1;
                end else if($feof(f)) eof=1; else $fatal(1,"Malformed component input");
            end
            @(posedge clk); #0.1;
            history={history[5:0],valid};
            if(ov!==history[6]) $fatal(1,"Word latency");
            if(ov) begin
                expected=pending[seen%8];
                if({status,corrected}!==expected) $fatal(1,"Word mismatch at %0d",seen);
                seen+=1;
            end
            tick+=1;
        end
        $display("NEON_BCH256_WORD_PASS words=%0d",seen);
        $finish;
    end
endmodule

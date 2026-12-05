`timescale 1ns/1ps
module tb_qc_outer_locator;
    reg clk=0,rst=1,iv=0;always #1.6 clk=~clk;
    reg [19:0] syndrome;wire [1:0] ov;wire [3:0] status;
    wire [19:0] first,second;
    for(genvar short_word=0;short_word<2;short_word=short_word+1) begin : geometry
        neon_qc_outer_locator dut(clk,rst,iv,syndrome[9:0],syndrome[19:10],short_word==1,
            ov[short_word],status[2*short_word+:2],first[10*short_word+:10],second[10*short_word+:10]);
    end
    reg [21:0] gold[0:1048575];integer sent=0,got=0,valid_full=0,valid_short=0;
    reg [21:0] expected;reg [1:0] code;reg [9:0] a,b;
    task automatic tick;
        integer k;
        begin
            @(posedge clk);#0.1;
            if(ov!=0) begin
                if(ov!==2'b11) $fatal(1,"Asymmetric outer locator valid");
                expected=gold[got];a=expected[19:10];b=expected[9:0];
                for(k=0;k<2;k+=1) begin
                    code=expected[21:20];
                    if(k && ((code>=2 && a>=824) || (code==3 && b>=824))) code=0;
                    if(status[2*k+:2]!==code) $fatal(1,"QC BCH status S=%h short=%d",got,k);
                    if(code==2 && first[10*k+:10]!==a) $fatal(1,"Single BCH root");
                    if(code==3 && !((first[10*k+:10]===a && second[10*k+:10]===b) ||
                                     (first[10*k+:10]===b && second[10*k+:10]===a)))
                        $fatal(1,"Dual BCH roots S=%h short=%d",got,k);
                    if(code!=0) begin if(k) valid_short+=1;else valid_full+=1;end
                end
                got+=1;
            end
            @(negedge clk);
        end
    endtask
    initial begin
        $readmemh("outer-oracle.mem",gold);repeat(5) @(negedge clk);rst=0;
        for(sent=0;sent<1048576;sent+=1) begin iv=1;syndrome=sent;tick();end
        iv=0;repeat(8) tick();
        if(got!=1048576 || valid_full!=523777 || valid_short!=339901) $fatal(1,"Outer exhaustive coverage");
        $display("NEON_QC_OUTER_PASS syndromes=%0d full_valid=%0d short_valid=%0d",got,valid_full,valid_short);
        $finish;
    end
endmodule

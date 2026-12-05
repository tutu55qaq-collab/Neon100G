`timescale 1ns/1ps
module tb_chase_component;
    reg clk=0,rst=1,start=0,taper=0; reg [1023:0] llr;
    reg [1:0] iter; reg [7:0] tie_start;
    wire ready,done; wire [255:0] hard; wire [1023:0] ext;
    neon_chase_component dut(clk,rst,start,llr,tie_start,iter,taper,ready,done,hard,ext);
    always #1.6 clk=~clk;
    reg [255:0] gh; reg [1023:0] ge;
    integer f,n=0,age,worst=0;
    initial begin
        f=$fopen("soft-components.txt","r"); if(!f) $fatal(1,"Missing vectors");
        repeat(4) @(negedge clk); rst=0;
        while($fscanf(f,"%d %d %d %h %h %h\n",tie_start,iter,taper,llr,gh,ge)==6) begin
            if(!ready) $fatal(1,"Component busy");
            start=1; @(negedge clk); start=0; age=1;
            while(!done && age<60) begin @(negedge clk); age+=1; end
            if(!done || hard!==gh || ext!==ge) begin
                for(integer i=0;i<256;i=i+1) if(hard[i]!==gh[i] || ext[4*i+:4]!==ge[4*i+:4])
                    $display("First mismatch pos=%d hard=%b/%b ext=%h/%h",i,hard[i],gh[i],ext[4*i+:4],ge[4*i+:4]);
                $fatal(1,"Component %d round %d taper %b",n,iter,taper);
            end
            if(age>worst) worst=age;
            n+=1;
        end
        if(n!=384) $fatal(1,"Component count");
        $display("NEON_CHASE_SOFT_PASS components=%0d output_llrs=%0d worst_clocks=%0d",n,n*256,worst); $finish;
    end
endmodule

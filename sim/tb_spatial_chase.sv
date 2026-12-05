`timescale 1ns/1ps
module tb_spatial_chase #(parameter WEAK=3,BOUNDED_VOTE=0,RANKED=0,HISTOGRAM=0);
    reg clk=0,rst=1,iv=0; reg [1023:0] llr; reg [7:0] tie_start; reg [1:0] iter;
    wire ov; wire [255:0] hard; wire [1023:0] ext;
    neon_spatial_chase #(.WEAK(WEAK),.BOUNDED_VOTE(BOUNDED_VOTE),.RANKED(RANKED),.HISTOGRAM(HISTOGRAM)) dut(clk,rst,iv,llr,tie_start,iter,ov,hard,ext);
    always #1.6 clk=~clk;
    if(BOUNDED_VOTE) begin : arithmetic_check
        `include "rtl/bch256_softvote.svh"
        integer tested=0,vote;
        initial begin
            for(integer best=0;best<64;best=best+1) if(best<=56 || best==63)
                for(integer alt=best;alt<64;alt=alt+1) if(alt<=56 || alt==63)
                    for(integer neg=0;neg<2;neg=neg+1) for(integer ch=-7;ch<=7;ch=ch+1)
                        for(integer iter=0;iter<4;iter=iter+1) begin
                            vote=(neg?-1:1)*(alt-best)-ch;
                            vote=(vote+(vote>0?1:-1))/2;
                            if(alt==63) vote=(neg?-1:1)*(iter+1);
                            if(best==63) vote=0;
                            if(vote>7) vote=7;if(vote< -7) vote=-7;
                            if(neon_bounded_vote(alt,best,neg,ch,iter)!==vote[3:0]) $fatal(1,"Feedback rounding");
                            tested+=1;
                        end
            $display("NEON_BOUNDED_VOTE_PASS cases=%0d",tested);
        end
    end
    reg [255:0] gh[0:383]; reg [1023:0] ge[0:383];
    reg [255:0] row_h; reg [1023:0] row_e;
    integer f,taper,actual,got=0,sent=0,pending=0,run_len=0,longest=0,ticks=0;
    task automatic accept_output;
        begin
            @(posedge clk); #0.1;
            if(ov) begin
                if(got>=sent || hard!==gh[got] || ext!==ge[got]) $fatal(1,"Spatial W=%d result %d",WEAK,got);
                got+=1;
            end
            ticks+=1;
            if(ticks>500) $fatal(1,"Spatial timeout");
        end
    endtask
    initial begin
        f=$fopen("soft-components.txt","r"); if(!f) $fatal(1,"Missing vectors");
        repeat(4) @(negedge clk);rst=0;
        while($fscanf(f,"%d %d %d %h %h %h\n",tie_start,iter,taper,llr,row_h,row_e)==6) begin
            actual=taper && iter>=2?(iter==2?5:3):6;
            if(actual==WEAK) begin
                gh[sent]=row_h;ge[sent]=row_e;sent+=1;iv=1;
                run_len+=1; if(run_len>longest) longest=run_len;
                accept_output();@(negedge clk);
                if(sent%29==0) begin iv=0;run_len=0;accept_output();@(negedge clk);end
            end
        end
        iv=0;
        while(got<sent) begin accept_output();@(negedge clk);end
        if(sent<48 || longest<29) $fatal(1,"Insufficient continuous traffic");
        $display("NEON_SPATIAL_PASS weak=%0d components=%0d checked_llrs=%0d max_consecutive=%0d",WEAK,got,256*got,longest);$finish;
    end
endmodule
module tb_spatial_3; tb_spatial_chase #(.WEAK(3)) test(); endmodule
module tb_spatial_5; tb_spatial_chase #(.WEAK(5)) test(); endmodule
module tb_spatial_6; tb_spatial_chase #(.WEAK(6)) test(); endmodule
module tb_spatial_3_bounded; tb_spatial_chase #(.WEAK(3),.BOUNDED_VOTE(1)) test(); endmodule
module tb_spatial_5_bounded; tb_spatial_chase #(.WEAK(5),.BOUNDED_VOTE(1)) test(); endmodule
module tb_spatial_6_bounded; tb_spatial_chase #(.WEAK(6),.BOUNDED_VOTE(1)) test(); endmodule
module tb_spatial_6_ranked; tb_spatial_chase #(.WEAK(6),.BOUNDED_VOTE(1),.RANKED(1)) test(); endmodule
module tb_spatial_6_hist; tb_spatial_chase #(.WEAK(6),.BOUNDED_VOTE(1),.RANKED(1),.HISTOGRAM(1)) test(); endmodule

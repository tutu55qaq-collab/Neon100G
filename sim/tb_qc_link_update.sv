`timescale 1ns/1ps
module tb_qc_link_update;
    `include "link-width.svh"
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg seed=0,sc;reg [4:0] sb,sr,sg;reg [55:0] sd;wire ready;
    reg issue=0,c,first;reg [4:0] r,g;
    wire v,wc;wire [4:0] wr,wg;wire [1623:0] post;wire [319:0] state;
    neon_qc_link_update #(.WIDTHS(WIDTHS),.POSTERIOR_CAP(CAP),.COMPACT(COMPACT),.LOCAL_WRITES(LOCAL_WRITES),.PIPE_INPUT(PIPE_INPUT)) dut(clk,rst,seed,sc,sb,sr,sg,sd,ready,
                          issue,c,r,g,first,v,wc,wr,wg,post,state,1'b0,1'b0,7'd0,2048'd0);
    integer seeds,requests,expected,readn,iss=0,received=0,active_edges=0,degree;
    reg ec;reg [4:0] er,eg;reg [1623:0] p;reg [319:0] s;
    initial begin
        seeds=$fopen("seed.txt","r");requests=$fopen("requests.txt","r");expected=$fopen("responses.txt","r");
        repeat(5) @(negedge clk);rst=0;
        for(integer i=0;i<2*256*32;i=i+1) begin
            seed=1;
            if($fscanf(seeds,"%d %d %d %d %h\n",sc,sb,sr,sg,sd)!=5) $fatal(1,"missing seed");
            @(posedge clk);if(!ready) $fatal(1,"uninitialised channel bank");@(negedge clk);
        end
        seed=0;
        while(received<11136) begin
            issue=iss<11136;
            if(issue && $fscanf(requests,"%d %d %d %d\n",c,r,g,first)!=4) $fatal(1,"missing group");
            @(posedge clk);
            if(issue) iss+=1;
            if(v) begin
                readn=$fscanf(expected,"%d %d %d %d %h %h\n",ec,er,eg,degree,p,s);
                if(readn!=6 || {wc,wr,wg}!=={ec,er,eg} || state!==s)
                    $fatal(1,"message group %0d ctx=%0d row=%0d z=%0d state=%h want=%h expected_tags=%d/%d/%d",received,wc,wr,wg,state,s,ec,er,eg);
                for(integer j=0;j<8;j=j+1) for(integer e=0;e<degree;e=e+1)
                    if(post[203*j+7*e+:7]!==p[203*j+7*e+:7])
                        $fatal(1,"posterior group=%0d lane=%0d bank=%0d",received,j,e);
                active_edges+=8*degree;received+=1;
            end
            if(iss==11136 && !v && received<11128) $fatal(1,"missing writeback");
            @(negedge clk);
        end
        $display("NEON_LINK_PASS groups=%0d checks=%0d active_edges=%0d",received,received*8,active_edges);
        $finish;
    end
endmodule

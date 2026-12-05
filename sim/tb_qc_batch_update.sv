`timescale 1ns/1ps
module tb_qc_batch_update;
    `include "batch-config.svh"
    localparam N=8*WORDS;
    reg clk=0,rst=1,start=0,seed=0;always #1.6 clk=~clk;
    reg [4:0] bank,row,group_id;reg [6*N-1:0] llr;
    wire busy,done,valid;wire [4:0] layer,grp;wire [2:0] turn;
    wire [203*N-1:0] posterior;wire [40*N-1:0] state;
    neon_qc_batch_update #(.WORDS(WORDS),.STRIDED(STRIDED),.STATE38(STATE38)) dut(clk,rst,start,seed,bank,row,group_id,llr,busy,done,
        valid,layer,grp,turn,posterior,state);
    integer seeds,expected,value,issued=0,retired=0,cycles=0,first_retire=-1,last_retire=0,edges=0,degree;
    reg [4:0] er,eg;reg [2:0] et;reg [203*N-1:0] ep;reg [40*N-1:0] es;
    initial begin
        seeds=$fopen("seed.txt","r");expected=$fopen("responses.txt","r");
        repeat(5) @(negedge clk);rst=0;
        for(integer i=0;i<8192;i=i+1) begin
            if($fscanf(seeds,"%d %d %d %h\n",bank,row,group_id,llr)!=4) $fatal(1,"missing channel seed");
            seed=1;@(negedge clk);
        end
        seed=0;start=1;@(negedge clk);start=0;
        while(retired<5568) begin
            @(posedge clk);
            if(dut.issue) issued++;
            if(valid) begin
                if($fscanf(expected,"%d %d %d %d %h %h\n",et,er,eg,degree,ep,es)!=6 || {turn,layer,grp}!=={et,er,eg})
                    $fatal(1,"batch schedule %0d actual %d/%d/%d",retired,turn,layer,grp);
                if(state!==es) $fatal(1,"batch minimum or extrinsic sign group %0d actual=%h expected=%h",retired,state,es);
                for(integer j=0;j<N;j=j+1) for(integer e=0;e<degree;e=e+1)
                    if(posterior[203*j+7*e+:7]!==ep[203*j+7*e+:7]) $fatal(1,"posterior %0d lane %0d bank %0d",retired,j,e);
                if(first_retire<0) first_retire=cycles;
                last_retire=cycles;edges+=degree*N;retired++;
                if(done !== (retired==5568)) $fatal(1,"batch boundary %0d",retired);
            end
            cycles++;if(cycles>5590) $fatal(1,"batch took too many cycles");@(negedge clk);
        end
        if(issued!=5568 || last_retire-first_retire+1!=5568) $fatal(1,"bubble in forced six passes");
        $display("NEON_BATCH_PASS words=%0d clocks=%0d issues=%0d retires=%0d active_edges=%0d",WORDS,cycles,issued,retired,edges);
        $finish;
    end
endmodule

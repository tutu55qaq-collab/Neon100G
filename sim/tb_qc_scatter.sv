`timescale 1ns/1ps
module tb_qc_scatter;
    reg clk=0,rst=1,load=0,issue=0;always #1.6 clk=~clk;
    reg [1:0] load_ctx,read_ctx;reg [6:0] pair_index;reg [4:0] layer;reg [3:0] grp;
    reg [2047:0] data;wire occupied,done;wire [1:0] finished;wire [1855:0] received;
    neon_qc_channel_scatter dut(clk,rst,load,load_ctx,pair_index,data,occupied,done,finished,issue,read_ctx,layer,grp,received);
    integer source,answers,compared=0;reg [1855:0] mask,expected;
    task automatic load_one(input integer word_number);
        begin
            while(occupied) @(negedge clk);
            load_ctx=word_number%4;
            for(integer k=0;k<128;k=k+1) begin
                load=1;pair_index=k;
                if($fscanf(source,"%h\n",data)!=1) $fatal(1,"short input");
                @(negedge clk);
                if(k%13==11) begin load=0;@(negedge clk);end
            end
            load=0;
            while(!done) @(negedge clk);
            if(finished!==word_number%4) $fatal(1,"wrong completed context");
        end
    endtask
    task automatic read_one(input integer word_number);
        begin
            read_ctx=word_number%4;
            for(integer r=0;r<29;r=r+1) for(integer g=0;g<16;g=g+1) begin
                if($fscanf(answers,"%h %h\n",mask,expected)!=2) $fatal(1,"short reference");
                issue=1;layer=r;grp=g;@(posedge clk);#0.2;
                if((received & mask)!==expected) $fatal(1,"channel mismatch word=%d row=%d group=%d",word_number,r,g);
                compared+=$countones(mask)/4;@(negedge clk);
            end
            issue=0;
        end
    endtask
    initial begin
        source=$fopen("input.hex","r");answers=$fopen("reads.hex","r");
        repeat(4) @(negedge clk);rst=0;
        load_one(0);
        for(integer w=1;w<6;w=w+1) begin
            fork
                load_one(w);
                read_one(w-1);
            join
        end
        read_one(5);
        if(compared!=393216) $fatal(1,"incomplete comparison %d",compared);
        $display("NEON_SCATTER_PASS words=6 comparisons=%0d",compared);$finish;
    end
endmodule

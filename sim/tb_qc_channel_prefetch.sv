`timescale 1ns/1ps
module tb_qc_channel_prefetch #(parameter AHEAD=0);
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg load=0,request=0,consume=0;
    reg [3:0] load_ctx=0,request_ctx=0;reg [4:0] request_layer=0;
    reg [6:0] pair_index=0;reg [2047:0] raw=0;
    wire loaded,ready,valid,available;wire [3:0] loaded_ctx,current_ctx;wire [4:0] current_layer;
    wire [29695:0] actual;
    neon_qc_channel_prefetch #(.EARLY_ISSUE(AHEAD)) dut(clk,rst,load,load_ctx,pair_index,raw,loaded,loaded_ctx,
        request,request_ctx,request_layer,ready,valid,current_ctx,current_layer,consume,actual,available);
    integer input_file,reference_file,received=0,released=0,checked=0;
    reg [28:0] active;reg [29695:0] expected;
    always @(posedge clk) if(!rst && loaded) begin
        if(loaded_ctx!=received%16) $fatal(1,"load completion out of order");
        received<=received+1;
    end
    task check_operands(input integer w,r);
        if(current_ctx!=w%16 || current_layer!=r) $fatal(1,"prefetch tag %d %d",w,r);
        for(integer b=0;b<29;b=b+1) if(active[b] && actual[1024*b+:1024]!==expected[1024*b+:1024])
            $fatal(1,"raw channel word %d layer %d operand %d",w,r,b);
    endtask
    initial begin
        input_file=$fopen("input.hex","r");reference_file=$fopen("expected.hex","r");
        repeat(4) @(negedge clk);rst=0;
        fork
            begin
                for(integer w=0;w<20;w=w+1) begin
                    while(w>=released+16) @(negedge clk);
                    for(integer p=0;p<128;p=p+1) begin
                        if(w%3==2 && p%11==7) begin load=0;repeat(3) @(negedge clk);end
                        load=1;load_ctx=w%16;pair_index=p;
                        if($fscanf(input_file,"%h\n",raw)!=1) $fatal(1,"missing received column pair");
                        @(negedge clk);
                    end
                    load=0;
                end
            end
            begin
                while(received<16) @(negedge clk);
                for(integer w=0;w<20;w=w+1) begin
                    while(received<=w) @(negedge clk);
                    for(integer r=0;r<29;r=r+1) begin
                        if($fscanf(reference_file,"%h %h\n",active,expected)!=2) $fatal(1,"missing expected layer");
                        request=1;request_ctx=w%16;request_layer=r;
                        while(!ready) @(negedge clk);
                        @(negedge clk);request=0;
                        while(!available) @(negedge clk);
                        if(valid) check_operands(w,r);
                        if((w+r)%7==2) repeat(4) begin
                            @(negedge clk);if(!valid) $fatal(1,"lost buffered layer");
                            check_operands(w,r);
                        end
                        checked=checked+256*$countones(active);
                        consume=1;@(negedge clk);check_operands(w,r);consume=0;
                    end
                    released=w+1;
                end
            end
        join
        if(received!=20 || checked!=20*65536) $fatal(1,"incomplete channel comparison");
        $display("NEON_PREFETCH_PASS words=%0d checked_llrs=%0d",received,checked);$finish;
    end
    initial begin repeat(20000) @(posedge clk);$fatal(1,"channel timeout");end
endmodule

module tb_qc_channel_prefetch_ahead;
    tb_qc_channel_prefetch #(.AHEAD(1)) test();
endmodule

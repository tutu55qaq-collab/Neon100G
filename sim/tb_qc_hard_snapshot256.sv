`timescale 1ns/1ps
module tb_qc_hard_snapshot256;
    reg clk=0,rst=1,write_word=0,request=0;always #1.6 clk=~clk;
    reg [3:0] writer=0,reader=0;reg [4:0] layer=0;reg [2:0] pass_number=0;
    reg [7423:0] signs;wire [51967:0] post;
    for(genvar j=0;j<256;j=j+1) for(genvar e=0;e<29;e=e+1)
        assign post[203*j+7*e+:7]={signs[29*j+e],6'd0};
    wire valid;wire [3:0] saved;wire [2:0] saved_pass;wire [65535:0] hard;
    neon_qc_hard_snapshot256 dut(clk,rst,write_word,writer,layer,post,request,reader,pass_number,valid,saved,saved_pass,hard);
    integer source,reference,comparisons=0;reg [65535:0] expected;
    task automatic write_layers(input integer ctx);
        writer=ctx;
        for(integer r=0;r<29;r=r+1) begin
            if($fscanf(source,"%h\n",signs)!=1) $fatal(1,"truncated layer data");
            write_word=1;layer=r;@(negedge clk);
        end
        write_word=0;
    endtask
    task automatic check_word(input integer ctx,input integer iteration);
        reader=ctx;pass_number=iteration;request=1;
        if($fscanf(reference,"%h\n",expected)!=1) $fatal(1,"truncated natural word");
        #0.1;
        while(!valid || saved!==reader || saved_pass!==pass_number) @(negedge clk);
        repeat(3) begin if(hard!==expected) $fatal(1,"word %d pass %d differs",ctx,iteration);@(negedge clk);end
        comparisons=comparisons+65536;request=0;
    endtask
    initial begin
        source=$fopen("layers.hex","r");reference=$fopen("natural.hex","r");
        repeat(4) @(negedge clk);rst=0;
        write_layers(0);
        for(integer w=1;w<20;w=w+1) begin
            fork
                write_layers(w%16);
                check_word((w-1)%16,(w-1)%7+1);
            join
        end
        check_word(3,6);
        // With identical context and pass tags, each new layer write must
        // invalidate the previously delivered snapshot.
        write_layers(3);
        if(valid) $fatal(1,"stale snapshot survived context reuse");
        check_word(3,6);
        $display("NEON_HARD256_PASS words=21 bits=%0d",comparisons);$finish;
    end
    initial begin repeat(2000) @(posedge clk);$fatal(1,"snapshot watchdog");end
endmodule

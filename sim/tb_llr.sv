`timescale 1ns/1ps
module tb_llr;
    reg clk=0, rst=1, valid=0;
    always #1.6 clk=~clk;
    reg [511:0] data=0;
    reg [15:0] gx=0, gy=0;
    wire out_valid;
    wire [127:0] llrs;
    neon_llr_demap dut(clk,rst,valid,data,gx,gy,out_valid,llrs);
    reg [127:0] expected_pipe[0:3], expected;
    reg [3:0] ref_valid=0;
    reg [511:0] new_data;
    reg [15:0] new_gx,new_gy;
    integer vectors,capture,fields,is_valid,in_count=0,out_count=0;
    initial begin
        vectors=$fopen("llr-vectors.txt","r");
        capture=$fopen("llr-capture.txt","w");
        if (!vectors || !capture) $fatal(1,"LLR test files");
        repeat (2) @(negedge clk);
        rst=0;
        while (!$feof(vectors)) begin
            fields=$fscanf(vectors,"%d %h %h %h %h",is_valid,new_gx,new_gy,new_data,expected);
            if (fields==5) begin
                @(negedge clk);
                valid=is_valid; gx=new_gx; gy=new_gy; data=new_data;
                @(posedge clk); #0.1;
                for (integer i=3;i>0;i=i-1) expected_pipe[i]=expected_pipe[i-1];
                expected_pipe[0]=expected;
                ref_valid={ref_valid[2:0],valid};
                if (valid) in_count=in_count+1;
                if (out_valid!==ref_valid[3]) $fatal(1,"LLR valid latency");
                if (out_valid) begin
                    if (llrs!==expected_pipe[3]) $fatal(1,"LLR output %0d",out_count);
                    $fdisplay(capture,"%032h",llrs);
                    out_count=out_count+1;
                end
            end else if (!$feof(vectors)) $fatal(1,"LLR vector record");
        end
        $fclose(vectors); $fclose(capture);
        if (in_count!=out_count || out_count==0) $fatal(1,"LLR output count");
        $display("NEON_LLR_PASS beats=%0d",out_count);
        $finish;
    end
endmodule

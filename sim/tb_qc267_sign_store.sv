`timescale 1ns/1ps
module tb_qc267_sign_store;
    reg clk=0,rst=1;always #1.6 clk=!clk;
    reg [6:0] phase=0;reg [3:0] visit_no=0;reg [7742:0] signs=0;reg [239:0] tokens=0;
    reg req=0;reg [1:0] lane;reg [3:0] ticket;reg [6:0] pair_no;
    wire valid;wire [511:0] data;
    neon_qc267_sign_store dut(clk,rst,phase,visit_no,signs,tokens,req,lane,ticket,pair_no,valid,data);
    integer source_file,vector_file,expected_file,clock_count,codeword,which,returned=0,sent=0,done,read_count;
    reg [511:0] expected;reg [15:0] request_id;
    initial begin
        source_file=$fopen("pins.hex","r");vector_file=$fopen("requests.txt","r");expected_file=$fopen("columns.hex","r");
        repeat(5) @(negedge clk);rst=0;
        for(clock_count=0;clock_count<6200 && returned<24*128;clock_count+=1) begin
            phase=clock_count%84;visit_no=(clock_count/84)%16;
            if(phase==0) begin
                tokens[15*visit_no+:15]=0;
                if(clock_count/84<8) begin
                    tokens[15*visit_no+:3]=7;
                    for(integer j=0;j<3;j+=1) tokens[15*visit_no+3+4*j+:4]=(clock_count/84+5*j)%16;
                end
            end
            if(!$feof(source_file)) begin read_count=$fscanf(source_file,"%h",signs);if(read_count!=1) signs=0;end
            else signs=0;
            req=clock_count>=1511 && sent<24*128 && clock_count%17!=6;
            if(req) begin
                if($fscanf(vector_file,"%d %d",codeword,which)!=2) $fatal(1,"Missing read request");
                lane=codeword%3;ticket=(codeword/3+5*lane)%16;pair_no=which;sent+=1;
            end
            @(posedge clk);
            if(valid) begin
                if($fscanf(expected_file,"%h",expected)!=1 || data!==expected)
                    $fatal(1,"final producer capture word=%0d pair=%0d actual=%h expected=%h",returned/128,returned%128,data,expected);
                returned+=1;
            end
            @(negedge clk);
        end
        if(returned!=24*128 || sent!=returned) $fatal(1,"Incomplete natural hard output");
        $display("QC267_SIGN_STORE_PASS pairs=%0d checked_bits=%0d",returned,512*returned);$finish;
    end
endmodule

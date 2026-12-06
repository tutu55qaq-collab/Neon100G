`timescale 1ns/1ps
module tb_qc_cyclic_channel #(parameter REORDER=0);
    reg clk=0,rst=1,in_valid=0;always #1.6 clk=~clk;
    reg [4:0] chunks=0;reg [1791:0] in_data=0;
    reg [3:0] released=0;reg [27:0] req=0;reg [307:0] rows=0;
    wire ready,bad;wire [27:0] returned;wire [1791:0] values;
    wire ring_ready,ring_valid;
    wire [4:0] ring_chunks;wire [1791:0] ring_data;
    if(REORDER) begin
        neon_qc_column_reorder reorder(clk,rst,in_valid,chunks,in_data,ready,ring_ready,ring_chunks,ring_data);
        assign ring_valid=|ring_chunks;
    end else begin
        assign ring_chunks=chunks,ring_data=in_data,ring_valid=in_valid,ready=ring_ready;
    end
    neon_qc_cyclic_channel dut(clk,rst,ring_valid,ring_chunks,ring_data,ring_ready,released,req,rows,returned,values,bad);
    reg [1791:0] expected,wanted[0:3];reg [27:0] flags[0:3];
    integer input_file,read_file,n,t=0,reads=0,writes=0,total_releases=0,read_checks=0;
    for(genvar b=0;b<28;b=b+1) begin
        always @(posedge clk) if(!rst && req[b] && dut.banks[b].index<dut.push && dut.banks[b].ra==dut.banks[b].wa)
            $fatal(1,"physical ingress collision at clock=%0d bank=%0d",t,b);
    end
    initial begin
        input_file=$fopen("ingress.txt","r");read_file=$fopen("requests.hex","r");
        if(!input_file || !read_file) $fatal(1,"missing samples or first-use request trace");
        repeat(3) @(negedge clk);rst=0;
        while(!$feof(read_file)) begin
            n=$fscanf(read_file,"%h %h %h %h\n",req,rows,expected,released);
            if(n!=4) $fatal(1,"short request trace");
            chunks=0;in_valid=0;
            if(t>0 && !$feof(input_file)) begin
                n=$fscanf(input_file,"%d %h\n",chunks,in_data);
                if(n!=2) $fatal(1,"malformed ingress beat");in_valid=|chunks;
            end
            flags[t%4]=req;wanted[t%4]=expected;
            @(posedge clk);
            if(bad || (in_valid && !ready)) $fatal(1,"input blocked or premature release clock=%0d",t);
            if(in_valid) writes+=chunks;total_releases+=released;
            for(integer b=0;b<28;b=b+1) if(req[b]) reads+=1;
            if(t>=3) begin
                if(returned!==flags[(t-3)%4]) $fatal(1,"read pipeline slip clock=%0d",t);
                for(integer b=0;b<28;b=b+1) if(returned[b]) begin
                    if(values[64*b+:64]!==wanted[(t-3)%4][64*b+:64]) $fatal(1,"wrong LLR chunk clock=%0d bank=%0d",t,b);
                    read_checks+=1;
                end
            end
            @(negedge clk);t+=1;
        end
        if(writes!=1044480 || reads!=writes || read_checks!=reads || total_releases!=255 || dut.resident!=0)
            $fatal(1,"incomplete real word traffic");
        $display("NEON_CYCLIC_CHANNEL_PASS clocks=%0d chunks=%0d releases=%0d",t,read_checks,total_releases);$finish;
    end
endmodule

module tb_qc_column_channel;
    tb_qc_cyclic_channel #(.REORDER(1)) test();
endmodule

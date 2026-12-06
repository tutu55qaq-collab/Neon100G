`timescale 1ns/1ps
module tb_qc_cyclic_channel #(parameter REORDER=0, LOCAL_PIPE=0);
    reg clk=0,rst=1,in_valid=0;always #1.6 clk=~clk;
    reg [4:0] chunks=0;reg [1791:0] in_data=0;
    reg [3:0] released=0;reg [27:0] req=0;reg [307:0] rows=0;
    wire ready,bad;wire [27:0] returned;wire [1791:0] values;
    wire ring_ready,ring_valid;
    wire [4:0] ring_chunks;wire [1791:0] ring_data;
    if(REORDER) begin
        wire can_move;wire [4:0] column_count;wire [1791:0] columns;
        neon_qc_column_reorder #(.LOCAL_PIPE(LOCAL_PIPE)) reorder(clk,rst,in_valid,chunks,in_data,ready,can_move,column_count,columns);
        if(LOCAL_PIPE>=2)
            neon_qc267_ring_skid skid(clk,rst,column_count,columns,can_move,ring_ready,ring_chunks,ring_data);
        else assign can_move=ring_ready,ring_chunks=column_count,ring_data=columns;
        assign ring_valid=|ring_chunks;
    end else begin
        assign ring_chunks=chunks,ring_data=in_data,ring_valid=in_valid,ready=ring_ready;
    end
    neon_qc_cyclic_channel #(.HARD_OUTPUT(LOCAL_PIPE)) dut(clk,rst,ring_valid,ring_chunks,ring_data,ring_ready,released,req,rows,returned,values,bad);
    reg [1791:0] expected,wanted[0:3];reg [27:0] flags[0:3];
    integer input_file,read_file,n,t=0,reads=0,writes=0,total_releases=0,read_checks=0;
    for(genvar b=0;b<28;b=b+1) begin
        always @(posedge clk) if(!rst && req[b] && dut.banks[b].index<dut.push && dut.banks[b].ra==dut.banks[b].wa)
            $fatal(1,"physical ingress collision at clock=%0d bank=%0d",t,b);
    end
    initial begin
        input_file=$fopen("ingress.txt","r");read_file=$fopen("requests.hex","r");
        if(!input_file || !read_file) $fatal(1,"missing samples or first-use request trace");
        if(LOCAL_PIPE) #140;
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

module tb_qc267_local_ring;
    tb_qc_cyclic_channel #(.REORDER(1),.LOCAL_PIPE(1)) test();
endmodule
module tb_qc267_elastic_ring;
    tb_qc_cyclic_channel #(.REORDER(1),.LOCAL_PIPE(2)) test();
endmodule
module tb_qc267_credit_ring;
    tb_qc_cyclic_channel #(.REORDER(1),.LOCAL_PIPE(3)) test();
endmodule
module tb_qc267_clustered_ring;
    tb_qc_cyclic_channel #(.REORDER(1),.LOCAL_PIPE(4)) test();
endmodule

`timescale 1ns/1ps
module tb_qc267_reorder_stalls;
    reg clk=0,rst=1,source_valid=0,take=0;
    always #1.6 clk=~clk;
    reg [4:0] incoming=0;
    reg [1791:0] data=0;
    wire in_ready,room;
    wire [4:0] staged,count;
    wire [1791:0] staged_data,result;
    neon_qc_column_reorder #(.LOCAL_PIPE(4)) reorder(clk,rst,source_valid,incoming,data,in_ready,room,staged,staged_data);
    neon_qc267_ring_skid queue(clk,rst,staged,staged_data,room,take,count,result);
    function automatic [3:0] raw_nibble(input integer n);
        reg [31:0] x;
        x=(n+32'h9267)*32'h7feb352d;
        raw_nibble=x[3:0]^x[15:12]^x[31:28];
    endfunction
    function automatic integer inverse_lift();
        for(integer i=1;i<256;i=i+2) if((237*i)%256==1) inverse_lift=i;
    endfunction
    localparam INVERSE=inverse_lift(),TOTAL=24576;
    integer written=0,readback=0,cycles=0,blocked=0,held=0;
    reg [31:0] random_bits=32'h26712;
    reg waiting=0;
    reg [4:0] held_count;
    reg [1791:0] held_data;
    initial begin
        repeat(4) @(negedge clk);
        rst=0;
        while(readback<TOTAL) begin
            if(!source_valid) begin
                incoming=random_bits[4:0]%28+1;
                if(incoming>TOTAL-written) incoming=TOTAL-written;
                source_valid=(incoming!=0 && random_bits[9:8]!=0);
                for(integer j=0;j<448;j=j+1) data[4*j+:4]=raw_nibble(16*written+j);
            end
            take=!(cycles>=180 && cycles<680) && random_bits[6:5]!=0;
            @(posedge clk);
            if(waiting && (count!==held_count || result!==held_data)) $fatal(1,"skid changed a held transfer");
            waiting=count!=0 && !take;
            if(waiting) begin held_count=count;held_data=result;held+=1;end
            if(source_valid && in_ready) begin written+=incoming;source_valid<=0;end
            else if(source_valid) blocked+=1;
            if(take && count!=0) begin
                for(integer j=0;j<16*count;j=j+1) begin
                    integer n;
                    n=16*readback+j;
                    if(result[4*j+:4]!==raw_nibble((n/256)*256+((n%256)*INVERSE)%256))
                        $fatal(1,"reordered soft value %0d differs after stalls",n);
                end
                readback+=count;
            end
            random_bits={random_bits[30:0],random_bits[31]^random_bits[21]^random_bits[1]^random_bits[0]};
            cycles+=1;
            if(cycles>20000 || readback>written) $fatal(1,"invalid reorder accounting");
            @(negedge clk);
        end
        if(written!=TOTAL || blocked<500 || held<500) $fatal(1,"missing long stall or final data");
        $display("QC267_SKID_PASS chunks=%0d cycles=%0d held=%0d blocked=%0d",readback,cycles,held,blocked);
        $finish;
    end
endmodule

module tb_qc_column_channel;
    tb_qc_cyclic_channel #(.REORDER(1)) test();
endmodule

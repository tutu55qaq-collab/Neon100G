`timescale 1ns/1ps
module tb_qc267_retirement;
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg [2:0] first=0,retired=0,scan=0;reg [47:0] tags=0,done_tags=0,scan_tags=0;
    reg [8:0] rounds=0;reg [5:0] group_no=0;reg [3068:0] items=0;
    wire space,fault,valid;wire [1022:0] data;wire [15:0] tag;wire [2:0] passes;wire [5:0] group_out;
    integer tick=0,seen=0,held=0,peak_blocked=0;reg was_held=0;reg [1047:0] prior;
    wire ready=tick%19>=4 && tick%1700>=120;
    neon_qc267_retirement dut(clk,rst,first,retired,tags,done_tags,rounds,scan,scan_tags,group_no,items,
        space,fault,valid,ready,data,tag,passes,group_out);
    function automatic [1022:0] pattern(input integer word_no,block_no);
        reg [1023:0] result;
        begin
            for(integer k=0;k<32;k=k+1)
                result[32*k+:32]=(32'h9e3779b9*(1+word_no+k))^(32'h85ebca6b*(block_no+3*k));
            pattern=result[1022:0];
        end
    endfunction
    always @(posedge clk) if(!rst) begin
        if(fault) $fatal(1,"ticket reused before last constituent");
        if(was_held && (!valid || {tag,passes,group_out,data}!==prior)) $fatal(1,"stalled read changed");
        was_held=valid && !ready;prior={tag,passes,group_out,data};
        if(was_held) held+=1;
        if(valid && ready) begin
            if(tag!==seen/57 || group_out!==seen%57 || passes!==1+(tag%7) || data!==pattern(seen/57,seen%57))
                $fatal(1,"ordered ticket %0d tag=%0d group=%0d passes=%0d",seen,tag,group_out,passes);
            seen+=1;
        end
        tick<=tick+1;if(tick>30000) $fatal(1,"drain timeout");
    end
    initial begin
        repeat(3) @(negedge clk);rst=0;
        for(integer base=0;base<96;base=base+3) begin
            for(integer j=0;j<3;j=j+1) begin
                while(!space) begin peak_blocked+=1;@(negedge clk);end
                first=1<<j;tags[16*j+:16]=base+j;@(negedge clk);first=0;
                scan_tags[16*j+:16]=base+j;
            end
            for(integer g=0;g<57;g=g+1) begin
                scan=7;group_no=g;
                for(integer j=0;j<3;j=j+1) items[1023*j+:1023]=pattern(base+j,g);
                @(negedge clk);
            end
            scan=0;
            for(integer j=2;j>=0;j=j-1) begin
                retired=1<<j;done_tags[16*j+:16]=base+j;rounds[3*j+:3]=1+((base+j)%7);
                @(negedge clk);
            end
            retired=0;
        end
        while(seen<96*57) @(negedge clk);
        if(held==0 || peak_blocked==0) $fatal(1,"backpressure or ticket saturation untested");
        $display("QC267_RETIREMENT_PASS words=96 groups=5472 held=%0d blocked=%0d",held,peak_blocked);$finish;
    end
endmodule

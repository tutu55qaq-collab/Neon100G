`timescale 1ns/1ps
module tb_llr_rate_fifo #(parameter PIPE_BANKS=0, ROW_BITS=9, ULTRA_BANKS=16);
    reg clk=0,rst=1,valid=0,ready=0;
    always #1.6 clk=~clk;
    reg [4:0] count=0;
    reg [1791:0] din=0;
    wire accept,ov;
    wire [4:0] oc;
    wire [1663:0] dout;
    neon_llr_rate_fifo #(.PIPE_BANKS(PIPE_BANKS),.ROW_BITS(ROW_BITS),.ULTRA_BANKS(ULTRA_BANKS))
        dut(clk,rst,valid,count,din,accept,ready,ov,oc,dout);
    integer sent=0,received=0,rejections=0,peak=0,full_reads=0,full_writes=0;
    integer simultaneous=0,after_stall=0,ticks=0;
    reg held=0;
    reg [1663:0] held_bus;
    reg [4:0] held_count;
    function automatic [15:0] word(input integer id);
        reg [31:0] hash;
        begin
            hash=id*32'h9e3779b1;
            word=(hash>>16)^hash;
        end
    endfunction
    for(genvar b=0;b<28;b=b+1) begin
        always @(posedge clk) if(!rst && dut.write_enable[b] && dut.read_enable[b]
                && dut.banks[b].wa==dut.banks[b].ra) $fatal(1,"Collision in bank %0d",b);
    end
    task automatic tick(input integer chunks,input bit take);
        @(negedge clk);
        rst=0; valid=(chunks!=0); count=chunks; ready=take;
        for(integer i=0;i<112;i=i+1) din[i*16+:16]=word(sent+i);
        @(posedge clk);
        if(held && (ov!==1'b1 || oc!==held_count || dout!==held_bus))
            $fatal(1,"Output changed during backpressure");
        held=ov && !ready; held_count=oc; held_bus=dout;
        if(ov && ready) begin
            if(oc<1 || oc>26) $fatal(1,"Invalid output width");
            for(integer i=0;i<4*oc;i=i+1) begin
                if(dout[i*16+:16]!==word(received+i)) $fatal(1,"Reorder at symbol %0d",received+i);
            end
            received+=4*oc;
            if(oc==26) full_reads+=1;
        end
        if(valid && accept) begin sent+=4*count; if(count==28) full_writes+=1; end
        if(valid && !accept) rejections+=1;
        if(valid && accept && count==28 && ov && ready && oc==26) simultaneous+=1;
        if(sent-received>peak) peak=sent-received;
        if(received>sent) $fatal(1,"Underflow");
        ticks+=1;
    endtask
    initial begin
        repeat(3) @(negedge clk);
        repeat(100) tick(25,1);
        // 64 and 120 cycles of downstream stall, then a full 112-symbol input burst.
        repeat(64) tick(25,0);
        repeat(534) tick(28,1);
        repeat(2900) tick(25,1);
        repeat(120) tick(25,0);
        repeat(1000) tick(28,1);
        repeat(5100) tick(25,1);
        for(integer j=0;j<4;j=j+1) begin
            repeat(64) tick(25,0); repeat(576) tick(25,1);
        end
        if(rejections!=0) $fatal(1,"Unexpected pre-overload backpressure");
        after_stall=peak;
        // Force a full ring, resume full read and write, then drain its tail.
        repeat(900 << (ROW_BITS-9)) tick(28,0);
        if(rejections==0) $fatal(1,"Overload not flagged");
        repeat(650) tick(28,1);
        for(integer n=1;n<=28;n=n+1) tick(n,1);
        repeat(650 << (ROW_BITS-9)) tick(0,1);
        if(sent!=received || ov || dut.resident!=0 || !simultaneous || full_reads<1000)
            $fatal(1,"Drain or width failure");
        $display("NEON_LLR_FIFO_PASS ticks=%0d symbols=%0d pre_peak=%0d peak=%0d refused=%0d both=%0d read104=%0d write112=%0d",
                 ticks,received,after_stall,peak,rejections,simultaneous,full_reads,full_writes);
        $finish;
    end
endmodule

module tb_llr_banked_fifo;
    tb_llr_rate_fifo #(.PIPE_BANKS(1)) test();
endmodule

module tb_llr_cyclic_fifo;
    tb_llr_rate_fifo #(.PIPE_BANKS(1),.ROW_BITS(11),.ULTRA_BANKS(28)) test();
endmodule

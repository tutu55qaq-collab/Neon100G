`timescale 1ns/1ps
module tb_fifo_grant;
    reg clk=0, rst=1, stall=1;
    always #1.6 clk=~clk;
    reg [16:0] available=0;
    wire [6:0] symbols;
    wire [7:0] count;
    wire [4:0] phase;
    neon_fifo_grant dut(clk,rst,stall,available,symbols,count,phase);

    localparam integer CAPACITY=256*128;
    longint emitted, received, consumed;
    integer backlog, drops, high_water, last_symbols;
    reg [24:0] phases_seen=0;
    reg [3:0] grants_seen=0;

    task clear_fifo;
        @(negedge clk);
        rst=1; stall=1; available=0;
        @(posedge clk); #0.1;
        if (phase!==0 || symbols!==0 || count!==0) $fatal(1,"Reset failed");
        emitted=0; received=0; consumed=0; backlog=0; drops=0; high_water=0;
    endtask

    task tick(input bit stopping, input integer incoming);
        longint demand;
        integer expected, nraw;
        @(negedge clk);
        rst=0; stall=stopping; available=backlog+incoming;
        #0.1;
        if (phase!==(32*emitted)%25) $fatal(1,"Cursor before grant");
        expected=0; nraw=0;
        if (!stopping)
            for (integer candidate=100; candidate<=112; candidate=candidate+4) begin
                demand=(32*(emitted+candidate))/25-consumed;
                if (demand<=backlog+incoming) begin
                    expected=candidate;
                    nraw=demand;
                end
            end
        if (symbols!==expected[6:0] || count!==nraw[7:0])
            $fatal(1,"Grant mismatch at available=%0d phase=%0d",available,phase);
        if (symbols>0) grants_seen[(symbols-100)/4]=1;
        if (symbols==112) phases_seen[phase]=1;
        last_symbols=symbols;
        emitted=emitted+symbols;
        consumed=consumed+count;
        received=received+incoming;
        backlog=backlog-count;
        if (backlog+incoming>CAPACITY) begin
            if (incoming!=128) $fatal(1,"Unexpected partial overflow");
            drops=drops+1;
        end else backlog=backlog+incoming;
        if (backlog>high_water) high_water=backlog;
        @(posedge clk); #0.1;
        if (phase!==(32*emitted)%25 || backlog<0 || backlog>CAPACITY ||
            received!=consumed+drops*128+backlog)
            $fatal(1,"Post-grant conservation");
    endtask

    task isolated(input integer stopped, input integer repayment, input integer last_grant);
        clear_fifo();
        repeat (stopped) tick(1,128);
        repeat (repayment-1) tick(0,128);
        if (backlog<=0) $fatal(1,"Expected outstanding debt before last beat");
        tick(0,128);
        if (backlog!=0 || phase!=0 || drops!=0 || last_symbols!=last_grant)
            $fatal(1,"Isolated stop failed: stopped=%0d remaining=%0d",stopped,backlog);
        $display("NEON_REPAID stopped=%0d recovery=%0d last=%0d",stopped,repayment,last_grant);
    endtask

    task repeated(input integer running);
        clear_fifo();
        repeat (1000) begin
            repeat (64) tick(1,128);
            repeat (running) tick(0,128);
        end
        if (running==576 && (drops!=0 || backlog!=0)) $fatal(1,"Sustainable schedule");
        if (running==256 && drops==0) $fatal(1,"Overload failed to overflow");
        $display("NEON_FIFO running=%0d drops=%0d ending=%0d peak=%0d",running,drops,backlog,high_water);
    endtask

    initial begin
        clear_fifo();
        tick(0,0); tick(0,127); tick(0,1);
        if (emitted!=100 || backlog!=0) $fatal(1,"Startup availability");
        isolated(2,17,108);
        isolated(64,534,104);
        isolated(120,1000,112);
        repeated(576);
        repeated(256);
        if (phases_seen!={25{1'b1}} || grants_seen!=4'b1111)
            $fatal(1,"Missing grant or cursor coverage");
        $display("NEON_FIFO_PASS phases=25 grants=4");
        $finish;
    end
endmodule

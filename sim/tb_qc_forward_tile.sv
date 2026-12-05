`timescale 1ns/1ps
module tb_qc_forward_tile;
    `include "forward-shifts.svh"
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg write_valid=0,write_page=0,issue=0,page=0,clean,full;reg [$clog2(256/L)-1:0] wa,ra;
    reg [5:0] context_id;reg [L*203-1:0] data,want_p;reg [L*40-1:0] want_s;
    wire valid;wire [$clog2(256/L)+5:0] addr;wire [L*203-1:0] posterior;wire [L*40-1:0] state;
    neon_qc_forward_tile #(.LANES(L),.PACK_POST(PACK),.SHIFTS(OFFSETS),.EXPLICIT_CARRY(CARRY),.THRESHOLD_MIN(THRESHOLD),.POST_WIDTHS(PW),.CAVITY_WIDTHS(CW))
        dut(clk,rst,write_valid,write_page,wa,data,
        issue,page,ra,context_id,clean,full,valid,addr,posterior,state);
    reg [L*203-1:0] pg[0:15];reg [L*40-1:0] sg[0:15];reg [$clog2(256/L)+5:0] ag[0:15];
    integer f,sent=0,got=0,simultaneous=0;
    task automatic tick;
        begin
            @(posedge clk);#0.1;
            if(valid) begin
                if(posterior!==pg[got%16] || state!==sg[got%16] || addr!==ag[got%16])
                    $fatal(1,"QC forward tile mismatch at group %0d got address %0d expected %0d",got,addr,ag[got%16]);
                got+=1;
            end
            @(negedge clk);
        end
    endtask
    initial begin
        f=$fopen("forward.txt","r");if(!f) $fatal(1,"Missing forward tile vectors");
        repeat(5) @(negedge clk);rst=0;
        while($fscanf(f,"%d %d %d %h %d %d %d %d %d %d %h %h\n",write_valid,write_page,wa,data,
                         issue,page,ra,context_id,clean,full,want_p,want_s)==12) begin
            if(issue) begin pg[sent%16]=want_p;sg[sent%16]=want_s;ag[sent%16]={context_id,ra};sent+=1;end
            if(write_valid && issue) simultaneous+=1;
            tick();
        end
        write_valid=0;issue=0;repeat(10) tick();
        if(got!=sent || got!=16384/L || simultaneous!=16128/L) $fatal(1,"Incomplete forward tile trace");
        $display("NEON_QC_FORWARD_PASS groups=%0d simultaneous=%0d",got,simultaneous);$finish;
    end
endmodule

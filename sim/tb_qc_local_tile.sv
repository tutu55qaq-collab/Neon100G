`timescale 1ns/1ps
module tb_qc_local_tile;
    reg clk=0,rst=1,load=0,run=0,full=1;always #1.6 clk=~clk;
    reg [4:0] address;reg [1623:0] p;reg [319:0] s;
    wire [1623:0] out;wire [319:0] state;wire valid;wire [4:0] oa;
    neon_qc_local_tile dut(clk,rst,load,run,full,address,p,s,valid,oa,out,state);
    reg [1623:0] golden_p[0:15],p_next;reg [319:0] golden_s[0:15],s_next;
    reg [4:0] golden_a[0:15];
    integer input_fd,sent=0,returned=0,action,ticks=0;
    task automatic tick;
        begin
            @(posedge clk);#0.1;
            if(valid) begin
                if(oa!==golden_a[returned%16] || out!==golden_p[returned%16] || state!==golden_s[returned%16])
                    $fatal(1,"QC local memory feedback or signed arithmetic mismatch at request %d",returned);
                returned+=1;
            end
            ticks+=1;@(negedge clk);
        end
    endtask
    initial begin
        input_fd=$fopen("tile.txt","r");if(!input_fd) $fatal(1,"Missing tile vectors");
        repeat(4) @(negedge clk);rst=0;
        while($fscanf(input_fd,"%d %d %d %h %h\n",action,address,full,p_next,s_next)==5) begin
            load=action==1;run=action==2;
            if(load) begin p=p_next;s=s_next;end
            if(run) begin
                golden_p[sent%16]=p_next;golden_s[sent%16]=s_next;golden_a[sent%16]=address;sent+=1;
            end
            tick();
        end
        load=0;run=0;repeat(10) tick();
        if(sent!=returned || sent!=512) $fatal(1,"Incomplete QC tile");
        $display("NEON_QC_TILE_PASS groups=%0d lifted_checks=%0d",returned,returned*8);$finish;
    end
endmodule

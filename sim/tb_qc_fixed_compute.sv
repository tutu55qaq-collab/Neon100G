`timescale 1ns/1ps
module tb_qc_fixed_compute;
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg [4:0] issue=0,first=0,degree29=0;reg [47327:0] inputs=0;
    wire [4:0] retired;wire [47327:0] updated;
    neon_qc_fixed_compute dut(clk,rst,issue,first,degree29,inputs,retired,updated);
    integer infile,count,tick=0,event_tick,group,clean,degree,width,lane,seen=0,edge_count=0;
    reg [11135:0] raw,post;
    reg [2431:0] packed_next;
    reg [47327:0] expected_post[0:7];reg [10335:0] expected_state[0:7];
    reg [4:0] expected_valid[0:7],expected_degree[0:7];
    task read_event;
        count=$fscanf(infile,"%d %d %d %d %h %h %h\n",event_tick,group,clean,degree,raw,post,packed_next);
        if(count!=7 && !$feof(infile)) $fatal(1,"malformed check trace");
    endtask
    initial begin
        infile=$fopen("checks.hex","r");if(!infile) $fatal(1,"No received-word check trace");
        #140;repeat(3) @(negedge clk);rst=0;read_event();
        while(tick<=event_tick+8 && tick<3500) begin
            issue=0;first=0;degree29=0;inputs=0;
            while(count==7 && event_tick==tick) begin
                if(issue[group]) $fatal(1,"two layer groups on the same physical engine");
                issue[group]=1;first[group]=clean;degree29[group]=degree==29;width=group<4?64:16;
                for(integer j=0;j<width;j=j+1) begin
                    lane=64*group+j;
                    inputs[174*lane+:174]=raw[174*j+:174];
                    expected_post[tick%8][174*lane+:174]=post[174*j+:174];
                    expected_state[tick%8][38*lane+:38]=packed_next[38*j+:38];
                end
                read_event();
            end
            expected_valid[tick%8]=issue;expected_degree[tick%8]=degree29;
            @(posedge clk);#0.4;
            if(tick>=7) begin
                if(retired!==expected_valid[(tick-7)%8]) $fatal(1,"wrong retirement at clock %0d",tick);
                for(integer g=0;g<5;g=g+1) if(retired[g]) begin
                    for(integer j=0;j<(g<4?64:16);j=j+1) begin
                        lane=64*g+j;
                        if(updated[174*lane+:174]!==expected_post[(tick-7)%8][174*lane+:174] ||
                           dut.next_states[38*lane+:38]!==expected_state[(tick-7)%8][38*lane+:38])
                            $fatal(1,"real posterior/state differs at issue %0d group %0d lane %0d",tick-7,g,j);
                        seen=seen+1;edge_count=edge_count+28+expected_degree[(tick-7)%8][g];
                    end
                end
            end
            @(negedge clk);tick=tick+1;
        end
        if(count==7 || seen!=12*7424 || edge_count!=12*212480) $fatal(1,"incomplete lifted checks %0d edges %0d",seen,edge_count);
        $display("NEON_FIXED_COMPUTE_PASS checks=%0d edges=%0d",seen,edge_count);$finish;
    end
endmodule

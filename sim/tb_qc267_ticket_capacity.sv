`timescale 1ns/1ps
// Isolate ticket occupancy from decoder arithmetic. Frozen stop counts
// drive the control inputs only in this test. Actual BCH, CRC, payload
// backpressure, admission, LLR write credits and retirement remain active.
module neon_qc_recycling_inner(input wire clk,rst,input wire [266:0] issue,first,
    input wire [46457:0] channel,output wire ready,output wire [266:0] retire,output wire [46457:0] updated);
    reg [2:0] warm;always @(posedge clk) warm<=rst ? 3'd0 : {warm[1:0],1'b1};
    assign ready=warm[2];assign retire=0;assign updated=0;
endmodule
module neon_qc267_first_use(input wire clk,rst,put,input wire [6:0] pair_index,input wire [3:0] input_slot,
    input wire [2047:0] pair_data,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [1007:0] history,output wire [266:0] issue,load_first,output wire [46457:0] channel);
    assign issue=0;assign load_first=0;assign channel=0;
endmodule
module neon_qc267_final_signs(input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [1007:0] history,input wire [46457:0] updated,output wire [2:0] inner_zero,outer_zero,scan_valid,
    output wire [47:0] scan_tags,output wire [5:0] scan_group,output wire [3068:0] scan_hard);
    `include "sim/ticket_parameters.svh"
    reg [2:0] frozen[0:254];reg [1022:0] constituents[0:14534];
    initial begin $readmemh("rounds.hex",frozen);$readmemh("received-bch.hex",constituents);end
    wire [62:0] owner,following;wire [6:0] pos,npos;
    neon_qc267_layer_control #(.OFFSET(750)) cohort(phase,visit_index,history,owner,following,pos,npos);
    wire [3:0] due=visit_index-(GROUPS-1);
    wire [62:0] returning=history[63*due+:63];
    assign scan_group=pos>=1 && pos<=57 ? pos-1'b1 : 0;
    assign scan_tags=owner[6+:48];assign outer_zero=0;
    for(genvar j=0;j<3;j=j+1) begin
        wire [15:0] tag=owner[6+16*j+:16],done=returning[6+16*j+:16];
        assign scan_valid[j]=!rst && pos>=1 && pos<=57 && owner[j];
        assign scan_hard[1023*j+:1023]=constituents[57*tag+scan_group];
        assign inner_zero[j]=returning[j] && frozen[done]==returning[54+3*j+:3];
    end
endmodule
module tb_qc267_ticket_capacity;
    `include "sim/ticket_parameters.svh"
    reg clk=0,rst=1,adaptive=0;always #1.6 clk=~clk;
    reg [4:0] chunks;wire ir,ov,last,decision,crc,seq,fec,fault;wire [511:0] payload;wire [63:0] keep;
    neon_qc267_receiver #(.GROUPS(GROUPS),.INPUT_SLOTS(8)) dut(clk,rst,adaptive,64'h100000000,chunks!=0,
        chunks,1792'd0,ir,ov,1'b1,payload,keep,last,decision,crc,seq,fec,fault);
    integer peak[0:2],offered,stalls,seen,frames,checks,tick,source_tick,tickets,held_new;
    reg advance;
    initial for(integer mode=0;mode<2;mode=mode+1) begin
        rst=1;adaptive=mode;chunks=0;repeat(5) @(negedge clk);rst=0;
        offered=0;source_tick=0;seen=0;stalls=0;frames=0;checks=0;tick=0;held_new=0;advance=1;
        for(integer j=0;j<3;j=j+1) peak[j]=0;
        while(frames<512) begin
            if(advance) begin
                chunks=0;
                for(integer k=0;k<25;k=k+1) if((25*source_tick+k)%2112>=72 && offered+chunks<255*4096) chunks+=1;
                source_tick+=1;
            end
            @(posedge clk);
            advance=ir || chunks==0;
            if(chunks!=0 && ir) offered+=chunks;
            if(chunks!=0 && !ir) stalls+=1;
            if(fault) $fatal(1,"retirement or admission fault");
            if(dut.phase==0 && dut.has_word && !dut.has_ticket) held_new+=1;
            for(integer j=0;j<3;j=j+1) begin
                tickets=$countones(dut.ordered.occupied[j]);
                if(tickets>peak[j]) peak[j]=tickets;
            end
            if(dut.outer_fire) begin
                if(dut.emitted_tag!==seen/57 || dut.emitted_group!==seen%57) $fatal(1,"reordered ticket");
                seen+=1;
            end
            if(decision) begin if({crc,seq,fec}!==3'b111) $fatal(1,"BCH/CRC reference");checks+=1;end
            if(ov && last) frames+=1;
            tick+=1;if(tick>110000) $fatal(1,"ticket timeout");
            @(negedge clk);
        end
        if(checks!=512 || offered!=255*4096 || seen!=14535) $fatal(1,"incomplete capacity trace");
        $display("QC267_TICKET mode=%0d peak=%0d,%0d,%0d stalls=%0d blocked_visits=%0d",mode,peak[0],peak[1],peak[2],stalls,held_new);
        if(mode) $finish;
    end
endmodule

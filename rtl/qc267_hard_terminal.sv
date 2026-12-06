// Compile the QC stop and ordered retirement from exactly the same last
// update pins. The sixth-pass BCH check has a separate read service in SLR2.
module neon_qc267_hard_terminal(input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [46457:0] updated,input wire [2:0] issued,first,retired,input wire [47:0] tags,retired_tags,
    input wire [8:0] passes,retired_passes,output wire [2:0] inner_zero,output reg [47:0] sixth_history,
    output wire [1739:0] probe_write,output wire has_ticket,fault,out_valid,input wire ready,
    output wire [511:0] hard,output wire [15:0] emitted_tag,output wire [2:0] emitted_passes,
    output wire [6:0] emitted_pair);
    `include "rtl/qc267_stop_offset.svh"
    wire [7742:0] signs;wire [347:0] syndromes;
    for(genvar j=0;j<7743;j=j+1) assign signs[j]=updated[6*j+5];
    for(genvar j=0;j<3;j=j+1) always @(posedge clk) begin
        if(rst) begin
            for(integer a=0;a<16;a=a+1) sixth_history[3*a+j]<=0;
        end else if(phase==0) sixth_history[3*visit_index+j]<=issued[j] && passes[3*j+:3]==6;
    end
    neon_qc267_stream_checks parity(clk,phase,signs,syndromes);
    neon_qc267_stream_stop #(.OFFSET(STOP_OFFSET),.GROUPS(10)) stop(clk,rst,phase,visit_index,syndromes,inner_zero);
    wire [239:0] tickets;wire request,returned;wire [1:0] lane;wire [3:0] slot;wire [6:0] pair_no;
    wire [511:0] readback;
    neon_qc267_capture capture(clk,rst,phase,visit_index,signs,tickets,request,lane,slot,pair_no,
        returned,readback,sixth_history,probe_write);
    neon_qc267_natural_retirement ordered(clk,rst,phase,visit_index,issued,first,retired,tags,retired_tags,
        retired_passes,tickets,has_ticket,fault,request,lane,slot,pair_no,returned,readback,
        out_valid,ready,hard,emitted_tag,emitted_passes,emitted_pair);
endmodule

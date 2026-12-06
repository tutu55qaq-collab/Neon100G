// Last updates enter this block in physical check-pin order. The allocation,
// retirement and readout all use the production controller's word tags.
module neon_qc267_posterior_payload(input wire clk,rst,input wire [63:0] sequence_base,
    input wire [6:0] phase,input wire [3:0] visit_index,input wire [7742:0] signs,
    input wire [2:0] issued,first,retired,input wire [47:0] tags,retired_tags,input wire [8:0] retired_passes,
    output wire has_ticket,fault,output wire out_valid,input wire out_ready,output wire [511:0] payload,
    output wire [63:0] keep,output wire out_last,decision,crc_ok,seq_ok,fec_ok);
    wire [239:0] ticket_history;wire request,returned;wire [1:0] lane;wire [3:0] ticket;
    wire [6:0] pair_index;wire [511:0] returned_data;
    neon_qc267_sign_store capture(clk,rst,phase,visit_index,signs,ticket_history,request,lane,ticket,pair_index,returned,returned_data);
    wire natural_valid,natural_ready;wire [511:0] hard;
    wire [15:0] emitted_tag;wire [2:0] emitted_passes;wire [6:0] emitted_pair;
    neon_qc267_natural_retirement ordered(clk,rst,phase,visit_index,issued,first,retired,tags,retired_tags,retired_passes,
        ticket_history,has_ticket,fault,request,lane,ticket,pair_index,returned,returned_data,
        natural_valid,natural_ready,hard,emitted_tag,emitted_passes,emitted_pair);
    neon_qc267_natural_payload backend(clk,rst,sequence_base,natural_valid,hard,natural_ready,
        out_valid,out_ready,payload,keep,out_last,decision,crc_ok,seq_ok,fec_ok);
endmodule

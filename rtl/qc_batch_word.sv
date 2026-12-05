// Eight simultaneous lifted checks from one received word. Bank addresses and
// descriptors are shared across the words in a physical memory data port.
module neon_qc_batch_word #(parameter STRIDED=0)(
    input wire clk,rst,calc_valid,full,clean,read_first,use_head,
    input wire [86:0] offsets,input wire [144:0] destinations,
    input wire [1391:0] bank_read,input wire [319:0] old_state,
    output wire [1391:0] bank_write,output wire [1623:0] posterior,
    output wire [319:0] new_state,output wire valid
);
    `include "rtl/qc_link_layout.svh"
    function automatic [28:0] high_degree_banks(input [86:0] widths);
        for(integer b=0;b<29;b=b+1) high_degree_banks[b]=widths[3*b+:3]==7;
    endfunction
    wire [47:0] operands[0:28];
    wire [7:0] valid_lanes;
    for(genvar b=0;b<29;b=b+1) begin : bank
        wire [47:0] q=bank_read[48*b+:48];
        if(STRIDED) begin : single_group
            // z = group + 32*lane. Every lane reads one common RAM row.
            reg [47:0] aligned;
            always @(posedge clk) aligned<={q,q}>>(6*offsets[3*b+:3]);
            assign operands[b]=aligned;
        end else begin : adjacent_groups
            reg [47:0] previous,head;
            always @(posedge clk) begin
                previous<=q;
                if(read_first) head<=q;
            end
            wire [95:0] adjacent={use_head?head:q,previous};
            assign operands[b]=adjacent>>(6*offsets[3*b+:3]);
        end
        for(genvar j=0;j<8;j=j+1) begin : lane
            neon_qc_local_write #(.W(6),.MASK(qc_link_write_mask(b))) selected_write(
                destinations[5*b+:5],posterior[203*j+:203],bank_write[48*b+6*j+:6]);
        end
    end
    for(genvar j=0;j<8;j=j+1) begin : check
        wire [202:0] inputs;
        for(genvar b=0;b<29;b=b+1) begin : sign_extend
            wire [5:0] value=operands[b][6*j+:6];
            assign inputs[7*b+:7]={value[5],value};
        end
        neon_qc_min_sum_lane #(.POSTERIOR_CAP(31),.CAP_EDGES(high_degree_banks(QC_LINK_WIDTHS))) calc(
            clk,rst,calc_valid,full,inputs,clean?40'd0:old_state[40*j+:40],valid_lanes[j],
            posterior[203*j+:203],new_state[40*j+:40]);
    end
    assign valid=valid_lanes[0];
endmodule

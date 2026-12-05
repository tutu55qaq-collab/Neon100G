module neon_qc_check_array #(parameter LANES=1)(
    input wire clk,rst,in_valid,input wire [LANES-1:0] use_edge28,input wire [203*LANES-1:0] posterior_in,
    input wire [40*LANES-1:0] old_state,output wire [LANES-1:0] out_valid,
    output wire [203*LANES-1:0] posterior_out,output wire [40*LANES-1:0] new_state
);
    for(genvar z=0;z<LANES;z=z+1) begin : lifted
        neon_qc_min_sum_lane update(clk,rst,in_valid,use_edge28[z],posterior_in[203*z+:203],
            old_state[40*z+:40],out_valid[z],posterior_out[203*z+:203],new_state[40*z+:40]);
    end
endmodule

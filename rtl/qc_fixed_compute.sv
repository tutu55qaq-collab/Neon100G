// One local eight-check cluster. The first-pass flag, variables and check
// degree are sampled on the same edge that starts the shared state-RAM read.
module neon_qc_fixed_check8(
    input wire clk,rst,issue,first,degree29,input wire [1391:0] operands,input wire [303:0] old_states,
    output reg retire,output reg [1391:0] posterior,output reg [303:0] next_states
);
    reg valid_q,first_q,degree_q;
    reg [1391:0] input_q;
    always @(posedge clk) begin
        valid_q<=issue && !rst;first_q<=first;degree_q<=degree29;input_q<=operands;
    end
    wire [7:0] complete;
    for(genvar j=0;j<8;j=j+1) begin : lift
        wire [39:0] prior,new_state;wire [37:0] compressed;
        wire [202:0] values,updated;
        for(genvar e=0;e<29;e=e+1) begin : edge_value
            wire [5:0] q=input_q[174*j+6*e+:6];
            assign values[7*e+:7]={q[5],q};
            always @(posedge clk) posterior[174*j+6*e+:6]<=updated[7*e+:6];
        end
        neon_qc_state_unpack restore(old_states[38*j+:38],degree_q,prior);
        neon_qc_min_sum_lane #(.EXPLICIT_CARRY(3),.POSTERIOR_CAP(31),.CAP_EDGES(29'hfff))
            check(clk,rst,valid_q,degree_q,values,first_q?40'd0:prior,complete[j],updated,new_state);
        neon_qc_state_pack store(new_state,compressed);
        always @(posedge clk) next_states[38*j+:38]<=compressed;
    end
    always @(posedge clk) retire<=!rst && complete[0];
endmodule

module neon_qc_fixed_compute(
    input wire clk,rst,input wire [4:0] issue,first,degree29,input wire [47327:0] operands,
    output wire [4:0] retire,output wire [47327:0] posterior
);
    wire [10335:0] next_states,old_states;
    neon_qc_fixed_state #(.LOCAL_REGS(1)) state_return(clk,rst,1'b1,next_states,old_states);
    for(genvar cluster=0;cluster<34;cluster=cluster+1) begin : check_group
        localparam ENGINE=cluster/8;
        wire complete;
        neon_qc_fixed_check8 calc(clk,rst,issue[ENGINE],first[ENGINE],degree29[ENGINE],
            operands[1392*cluster+:1392],old_states[304*cluster+:304],complete,
            posterior[1392*cluster+:1392],next_states[304*cluster+:304]);
        if(cluster%8==0) assign retire[ENGINE]=complete;
    end
endmodule

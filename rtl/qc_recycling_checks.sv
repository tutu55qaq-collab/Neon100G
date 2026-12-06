// The storage read and the initial-channel sample take place on issue.
// The updated posterior and the next compressed state are stable seven
// clocks later, ready for the storage write on the eighth edge.
module neon_qc_recycling_triplet #(parameter [28:0] CAP_EDGES=29'h1fffffff,parameter CARRY_RANK=0)(
    input wire clk,rst,input wire [2:0] valid,first,input wire degree29,input wire [521:0] post_in,
    input wire [113:0] prior,output reg [2:0] retire,output reg [521:0] post_out,
    output reg [113:0] next_state
);
    wire [2:0] done;
    for(genvar word=0;word<3;word=word+1) begin : independent_word
        wire [202:0] input_values,updated;
        wire [39:0] old_state,new_state;wire [37:0] compressed;
        for(genvar e=0;e<29;e=e+1) begin
            wire [5:0] q=post_in[18*e+6*word+:6];
            assign input_values[7*e+:7]={q[5],q};
            always @(posedge clk) post_out[18*e+6*word+:6]<=updated[7*e+:6];
        end
        neon_qc_state_unpack expand(prior[38*word+:38],degree29,old_state);
        neon_qc_min_sum_lane #(.EXPLICIT_CARRY(3),.POSTERIOR_CAP(31),.CAP_EDGES(CAP_EDGES),.CARRY_RANK(CARRY_RANK))
            check(clk,rst,valid[word],degree29,input_values,first[word]?40'd0:old_state,done[word],updated,new_state);
        neon_qc_state_pack compact(new_state,compressed);
        always @(posedge clk) next_state[38*word+:38]<=compressed;
    end
    always @(posedge clk) retire<=rst?3'd0:done;
endmodule

module neon_qc_recycling_ultra #(parameter LOW=1,parameter [83:0] LONG_READ=0)(
    input wire clk,run,input wire [6:0] future_phase,input wire [10:0] future_cursor,
    input wire [71:0] new_word,output wire [71:0] previous
);
    reg [10:0] w0,w1,w2,r0,r1,r2,offset;
    always @(posedge clk) begin
        w0<=future_cursor;w1<=w0;w2<=w1;offset<=LONG_READ[future_phase]?LOW+84:LOW;
        r0<=future_cursor;r1<=r0-offset;r2<=r1;
    end
    URAM288_BASE ram(.CLK(clk),.SLEEP(1'b0),
        .ADDR_A({12'd0,w2}),.EN_A(run),.RDB_WR_A(1'b1),.DIN_A(new_word),.BWE_A(9'h1ff),.RST_A(1'b0),
        .ADDR_B({12'd0,r2}),.EN_B(run),.RDB_WR_B(1'b0),.DIN_B(72'd0),.BWE_B(9'd0),.RST_B(1'b0),.DOUT_B(previous),
        .OREG_CE_A(1'b1),.OREG_CE_B(1'b1),.OREG_ECC_CE_A(1'b1),.OREG_ECC_CE_B(1'b1),
        .INJECT_SBITERR_A(1'b0),.INJECT_DBITERR_A(1'b0),.INJECT_SBITERR_B(1'b0),.INJECT_DBITERR_B(1'b0));
endmodule

module neon_qc_recycling_check_state #(parameter REVISIT=1176)(input wire clk,run,input wire [10:0] cursor,
    input wire [10145:0] next_states,output wire [10145:0] old_states);
    wire [10151:0] w={6'd0,next_states};
    wire [10151:0] q;
    wire [10:0] prior_address=cursor-(REVISIT-8);
    for(genvar k=0;k<141;k=k+1) begin: bank
        URAM288_BASE ram(.CLK(clk),.SLEEP(1'b0),
            .ADDR_A({12'd0,cursor}),.EN_A(run),.RDB_WR_A(1'b1),.DIN_A(w[72*k+:72]),.BWE_A(9'h1ff),.RST_A(1'b0),
            .ADDR_B({12'd0,prior_address}),.EN_B(run),.RDB_WR_B(1'b0),.DIN_B(72'd0),.BWE_B(9'd0),.RST_B(1'b0),.DOUT_B(q[72*k+:72]),
            .OREG_CE_A(1'b1),.OREG_CE_B(1'b1),.OREG_ECC_CE_A(1'b1),.OREG_ECC_CE_B(1'b1),
            .INJECT_SBITERR_A(1'b0),.INJECT_DBITERR_A(1'b0),.INJECT_SBITERR_B(1'b0),.INJECT_DBITERR_B(1'b0));
    end
    assign old_states=q[10145:0];
endmodule

// Two data bits share one local select. O5 and O6 use the lower and upper
// halves of the same UltraScale+ LUT. Both outputs are combinational.
module neon_qc_dual_select #(parameter WIDTH=18)(input wire select_b,
    input wire [WIDTH-1:0] a,b,output wire [WIDTH-1:0] y);
    for(genvar k=0;k<WIDTH;k=k+2) begin : pair
        LUT6_2 #(.INIT(64'hff00f0f0ccccaaaa)) mux(
            .I0(a[k]),.I1(b[k]),.I2(a[k+1]),.I3(b[k+1]),.I4(select_b),.I5(1'b1),.O5(y[k]),.O6(y[k+1]));
    end
endmodule

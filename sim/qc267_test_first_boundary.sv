// The scoreboard drives natural column pairs and grants. Compare after the
// two physical SLR input stages, at each CNU's actual first consumption.
module neon_qc267_test_first_boundary(input wire clk,rst,put,input wire [6:0] pair_index,
    input wire [3:0] input_slot,input wire [2047:0] pair_data,input wire [6:0] phase,
    input wire [3:0] visit_index,input wire [1007:0] history,output wire [266:0] issue,first,
    output wire [46457:0] channel);
    neon_qc267_receiver rx(.clk(clk),.rst(rst),.adaptive(1'b1),.sequence_base(64'd0),
        .in_valid(1'b0),.in_chunks(5'd0),.llrs(1792'd0),.out_ready(1'b1));
    wire [62:0] token=phase==0 ? history[63*visit_index+:63] : 63'd0;
    wire [15:0] slot={12'd0,input_slot};
    initial begin
        force rx.warm=1'b1;force rx.put=put;force rx.pair_index=pair_index;
        force rx.written=slot;force rx.pair_data=pair_data;
        force rx.phase=phase;force rx.visit_index=visit_index;force rx.issued=token[2:0];
        force rx.first=token[5:3];force rx.tags=token[53:6];force rx.passes=token[62:54];
    end
    assign issue=rx.issue,first=rx.load_first,channel=rx.channel;
endmodule

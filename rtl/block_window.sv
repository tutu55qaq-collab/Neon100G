// Input components are in XI, XQ, YI, YQ order, oldest sample in low bits.
module neon_block_window #(parameter HALF=16, W=12) (
    input wire clk, rst, in_valid,
    input wire [4*HALF*W-1:0] samples,
    output wire [8*HALF*W-1:0] window
);
    for (genvar c=0; c<4; c=c+1) begin : component
        reg [HALF*W-1:0] history;
        reg [2*HALF*W-1:0] joined;
        always @(posedge clk) begin
            if (rst)
                history <= 0;
            else if (in_valid) begin
                joined <= {samples[c*HALF*W +: HALF*W], history};
                history <= samples[c*HALF*W +: HALF*W];
            end
        end
        assign window[c*2*HALF*W +: 2*HALF*W] = joined;
    end
endmodule

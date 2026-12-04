module neon_sample_quota (
    input  wire       clk,
    input  wire       rst,
    input  wire       accept,
    input  wire       catch_up,
    output wire [7:0] samples_per_adc,
    output wire [4:0] phase
);
    // 112 * 32/25 = 143 + 9/25. A normal 100-symbol beat consumes exactly 128.
    reg [4:0] cursor;
    wire carry = cursor >= 5'd16;
    assign phase = cursor;
    assign samples_per_adc = catch_up ? (carry ? 8'd144 : 8'd143) : 8'd128;

    always @(posedge clk) begin
        if (rst)
            cursor <= 0;
        else if (accept && catch_up)
            cursor <= carry ? cursor - 5'd16 : cursor + 5'd9;
    end
endmodule

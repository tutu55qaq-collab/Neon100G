// For a grant of 100 + 4*EXTRA_QUADS symbols, floor((phase + 32*grant)/25)
// is 128 + 5*EXTRA_QUADS plus at most one sample from the fractional cursor.
module neon_adc_step #(parameter integer EXTRA_QUADS=0) (
    input  wire [4:0] phase,
    output wire [7:0] count,
    output wire [4:0] next_phase
);
    localparam [7:0] BASE=128+5*EXTRA_QUADS;
    localparam [5:0] INCREMENT=3*EXTRA_QUADS;
    wire [5:0] fraction={1'b0,phase}+INCREMENT;
    wire carry=fraction>=6'd25;
    assign count=BASE+carry;
    assign next_phase=carry ? fraction-6'd25 : fraction;
endmodule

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
    wire [7:0] fast_count;
    wire [4:0] fast_next;
    neon_adc_step #(.EXTRA_QUADS(3)) peak(cursor,fast_count,fast_next);
    assign phase = cursor;
    assign samples_per_adc = catch_up ? fast_count : 8'd128;

    always @(posedge clk) begin
        if (rst)
            cursor <= 0;
        else if (accept && catch_up)
            cursor <= fast_next;
    end
endmodule

// available_per_adc counts samples that the input memory can serve on this beat.
// A partial final beat repays a 4- or 8-symbol tail without reading future data.
module neon_fifo_grant (
    input  wire clk, rst, stall,
    input  wire [16:0] available_per_adc,
    output reg  [6:0] symbols,
    output reg  [7:0] samples_per_adc,
    output reg  [4:0] phase
);
    wire [7:0] cost[0:3];
    wire [4:0] following[0:3];
    reg [4:0] next_phase;
    for (genvar q=0; q<4; q=q+1) begin : grant_size
        neon_adc_step #(.EXTRA_QUADS(q)) step(phase,cost[q],following[q]);
    end

    always @* begin
        symbols=0;
        samples_per_adc=0;
        next_phase=phase;
        if (!rst && !stall)
            for (integer q=0; q<4; q=q+1)
                if (available_per_adc>=cost[q]) begin
                    symbols=100+4*q;
                    samples_per_adc=cost[q];
                    next_phase=following[q];
                end
    end

    always @(posedge clk)
        if (rst) phase<=0;
        else phase<=next_phase;
endmodule

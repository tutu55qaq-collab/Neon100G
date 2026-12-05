// A write and a synchronous read per clock. Partition a single lifted word
// into native 72-bit slices, with an explicit BRAM/URAM choice for each slice.
module neon_qc_wide_post #(parameter WIDTH=1792,DEPTH=288,ULTRA_SLICES=8)(
    input wire clk,we,re,input wire [$clog2(DEPTH)-1:0] wa,ra,
    input wire [WIDTH-1:0] wd,output wire [WIDTH-1:0] rd
);
    for(genvar k=0;k<(WIDTH+71)/72;k=k+1) begin : slice
        localparam integer W=(k+1)*72<=WIDTH?72:WIDTH-72*k;
        if(k<ULTRA_SLICES) begin : ultra
            (* ram_style="ultra" *) reg [W-1:0] ram[0:DEPTH-1];reg [W-1:0] q;
            always @(posedge clk) begin if(we) ram[wa]<=wd[72*k+:W];if(re) q<=ram[ra];end
            assign rd[72*k+:W]=q;
        end else begin : block_ram
            (* ram_style="block" *) reg [W-1:0] ram[0:DEPTH-1];reg [W-1:0] q;
            always @(posedge clk) begin if(we) ram[wa]<=wd[72*k+:W];if(re) q<=ram[ra];end
            assign rd[72*k+:W]=q;
        end
    end
endmodule

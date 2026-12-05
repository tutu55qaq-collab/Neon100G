// Candidates 2k and 2k+1 differ at one physical position, including position 255.
module neon_bch256_chase_pair(
    input wire clk, rst, in_valid, base_odd,
    input wire [15:0] base_syndrome, toggle_syndrome,
    output reg out_valid, output reg [1:0] base_kind, toggled_kind,
    output reg [15:0] base_roots, toggled_roots
);
    wire [15:0] toggled=base_syndrome^toggle_syndrome;
    wire [15:0] odd=base_odd ? base_syndrome : toggled;
    wire [15:0] even=base_odd ? toggled : base_syndrome;
    wire ev;
    wire [1:0] ek;
    wire [7:0] e1,e2;
    neon_bch256_locator quadratic(clk,rst,in_valid,even[7:0],even[15:8],1'b0,ev,ek,e1,e2);

    // Entry zero describes the overall parity coordinate (log position 255).
    (* rom_style="distributed" *) reg [15:0] single[0:255];
    initial $readmemh("rtl/bch256_single.mem",single);
    reg [15:0] entry;
    reg [7:0] expected;
    reg [7:0] pos2,pos3,pos4;
    reg ok2,ok3,ok4;
    reg [3:0] polarity;
    always @(posedge clk) begin
        entry<=single[odd[7:0]]; expected<=odd[15:8];
        ok2<=entry[15:8]==expected; pos2<=entry[7:0];
        ok3<=ok2; pos3<=pos2; ok4<=ok3; pos4<=pos3;
        polarity<={polarity[2:0],base_odd};
        out_valid<=!rst && ev;
        base_kind<=polarity[3] ? {ok4,1'b0} : ek;
        toggled_kind<=polarity[3] ? ek : {ok4,1'b0};
        base_roots<=polarity[3] ? {pos4,8'd0} : {e1,e2};
        toggled_roots<=polarity[3] ? {e1,e2} : {pos4,8'd0};
    end
endmodule

// All columns in this bank have their first consumer in the same lifted row.
// A word occupies 84 consecutive addresses. Only one new word can be granted
// per visit, so three independent decoder slots share one physical read port.
module neon_qc267_first_bank #(parameter N=6, ULTRA=1, LAST_PAIR=0)(
    input wire clk,rst,put,input wire [6:0] pair_index,input wire [3:0] input_slot,
    input wire [N*1008-1:0] regular,input wire [N*16-1:0] fourth,
    input wire [3:0] next_slot,input wire [6:0] next_phase,
    output wire [12*N-1:0] q,output reg [4*N-1:0] extra);
    reg [6:0] write_phase;reg [3:0] write_slot;reg busy;
    wire [10:0] wa=84*write_slot+write_phase,ra=84*next_slot+next_phase;
    wire [12*N-1:0] d;
    for(genvar c=0;c<N;c=c+1) begin : orient
        assign d[12*c+:12]=regular[1008*c+12*write_phase+:12];
    end
    if(ULTRA) begin : u
        (* ram_style="ultra" *) reg [12*N-1:0] memory[0:1343];reg [12*N-1:0] value;
        always @(posedge clk) begin
            if(busy) memory[wa]<=d;
            value<=memory[ra];
        end
        assign q=value;
    end else begin : b
        (* ram_style="block" *) reg [12*N-1:0] memory[0:1343];reg [12*N-1:0] value;
        always @(posedge clk) begin
            if(busy) memory[wa]<=d;
            value<=memory[ra];
        end
        assign q=value;
    end
    reg [3:0] special_slot;
    reg special_write;
    wire [1:0] quarter=next_phase<21 ? 0 : next_phase<42 ? 1 : next_phase<63 ? 2 : 3;
    for(genvar c=0;c<N;c=c+1) begin : fourth_lift
        (* ram_style="distributed" *) reg [15:0] special[0:15];
        always @(posedge clk) begin
            if(special_write) special[special_slot]<=fourth[16*c+:16];
            extra[4*c+:4]<=special[next_slot][4*quarter+:4];
        end
    end
    always @(posedge clk) begin
        if(rst) begin busy<=0;write_phase<=0;special_write<=0;end
        else begin
            special_write<=put && pair_index==LAST_PAIR;
            if(put && pair_index==LAST_PAIR) begin
                write_slot<=input_slot;special_slot<=input_slot;write_phase<=0;busy<=1;
            end else if(busy) begin
                if(write_phase==83) begin busy<=0;write_phase<=0;end
                else write_phase<=write_phase+1'b1;
            end
        end
    end
endmodule

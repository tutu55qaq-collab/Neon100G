// Incoming 64-bit chunks stay in their original ring positions until the
// last first-use read of the oldest complete word. Each UltraRAM has one
// streaming write port and its own read address; no second full-word copy.
module neon_qc_cyclic_channel #(parameter ROW_BITS=11)(
    input wire clk,rst,in_valid,input wire [4:0] in_chunks,input wire [1791:0] in_data,
    output wire in_ready,input wire [3:0] release_words,
    input wire [27:0] requests,input wire [28*ROW_BITS-1:0] read_rows,
    output reg [27:0] returned,output wire [1791:0] values,output reg invalid_release
);
    localparam DEPTH=1<<ROW_BITS, CAPACITY=28*DEPTH, WIDTH=$clog2(CAPACITY+1);
    reg [WIDTH-1:0] resident;
    reg [4:0] write_bank;reg [ROW_BITS-1:0] write_row;
    wire [16:0] released={1'b0,release_words,12'd0};
    assign in_ready=!rst && in_chunks!=0 && in_chunks<=28 && resident<=CAPACITY-in_chunks;
    wire [4:0] push=in_valid && in_ready ? in_chunks : 0;
    wire [5:0] after_write={1'b0,write_bank}+push;
    wire [1791:0] aligned;
    neon_llr_rotate rotation(in_data,write_bank,aligned);
    reg [27:0] valid0,valid1;
    for(genvar b=0;b<28;b=b+1) begin : banks
        wire wrap=b<write_bank;
        wire [5:0] index=(wrap?b+28:b)-write_bank;
        wire [ROW_BITS-1:0] wa=write_row+wrap, ra=read_rows[b*ROW_BITS+:ROW_BITS];
        (* ram_style="ultra" *) reg [63:0] memory[0:DEPTH-1];
        reg [63:0] q,p0,p1;
        always @(posedge clk) begin
            if(index<push) memory[wa]<=aligned[64*b+:64];
            if(requests[b] && !rst) q<=memory[ra];
            p0<=q;p1<=p0;
        end
        assign values[64*b+:64]=p1;
    end
    always @(posedge clk) begin
        if(rst) begin
            resident<=0;write_bank<=0;write_row<=0;valid0<=0;valid1<=0;returned<=0;invalid_release<=0;
        end else begin
            if(released<=resident) resident<=resident+push-released;
            else begin invalid_release<=1;resident<=resident+push;end
            write_bank<=after_write>=28 ? after_write-28 : after_write;
            write_row<=write_row+(after_write>=28);
            valid0<=requests;valid1<=valid0;returned<=valid1;
        end
    end
endmodule

module neon_qc_column_channel(
    input wire clk,rst,in_valid,input wire [4:0] in_chunks,input wire [1791:0] in_data,
    output wire in_ready,input wire [3:0] release_words,input wire [27:0] requests,input wire [307:0] read_rows,
    output wire [27:0] returned,output wire [1791:0] values,output wire invalid_release
);
    wire accept;
    wire [4:0] count;
    wire [1791:0] column_data;
    neon_qc_column_reorder permutation(clk,rst,in_valid,in_chunks,in_data,in_ready,accept,count,column_data);
    neon_qc_cyclic_channel ring(clk,rst,|count,count,column_data,accept,release_words,requests,read_rows,
                                returned,values,invalid_release);
endmodule

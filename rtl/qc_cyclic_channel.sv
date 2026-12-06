// Incoming 64-bit chunks stay in their original ring positions until the
// last first-use read of the oldest complete word. Each UltraRAM has one
// streaming write port and its own read address; no second full-word copy.
module neon_qc_cyclic_channel #(parameter ROW_BITS=11, HARD_OUTPUT=0)(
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
        if(HARD_OUTPUT) begin : hard
            wire [71:0] ram_out;
            URAM288_BASE #(.OREG_A("TRUE"),.OREG_B("TRUE"),.USE_EXT_CE_A("TRUE"),.USE_EXT_CE_B("TRUE")) memory(
                .CLK(clk),.ADDR_A({{(23-ROW_BITS){1'b0}},ra}),.ADDR_B({{(23-ROW_BITS){1'b0}},wa}),
                .EN_A(requests[b] && !rst),.EN_B(index<push),.RDB_WR_A(1'b0),.RDB_WR_B(1'b1),
                .DIN_A(72'd0),.DIN_B({8'd0,aligned[64*b+:64]}),.DOUT_A(ram_out),.DOUT_B(),
                .BWE_A(9'd0),.BWE_B(9'h1ff),.OREG_CE_A(1'b1),.OREG_CE_B(1'b1),
                .RST_A(rst),.RST_B(rst),.SLEEP(1'b0),.OREG_ECC_CE_A(1'b0),.OREG_ECC_CE_B(1'b0),
                .INJECT_DBITERR_A(1'b0),.INJECT_DBITERR_B(1'b0),.INJECT_SBITERR_A(1'b0),.INJECT_SBITERR_B(1'b0));
            reg [63:0] response;
            always @(posedge clk) response<=ram_out[63:0];
            assign values[64*b+:64]=response;
        end else begin : inferred
            (* ram_style="ultra" *) reg [63:0] memory[0:DEPTH-1];
            reg [63:0] q,p0,p1;
            always @(posedge clk) begin
                if(index<push) memory[wa]<=aligned[64*b+:64];
                if(requests[b] && !rst) q<=memory[ra];
                p0<=q;p1<=p0;
            end
            assign values[64*b+:64]=p1;
        end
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

// A second beat absorbs the upstream transfer issued while the bank pauses.
// Upstream ready depends only on the local spill flag.
module neon_qc267_ring_skid(
    input wire clk,rst,input wire [4:0] chunks,input wire [1791:0] data,
    output wire ready,input wire take,output wire [4:0] out_chunks,output wire [1791:0] out_data);
    reg [1796:0] head,spill;
    reg live,full;
    wire pop=live && take;
    wire push=ready && chunks!=0;
    assign ready=!rst && !full;
    assign out_chunks=live ? head[1796:1792] : 0;
    assign out_data=head[1791:0];
    always @(posedge clk) begin
        if(rst) begin live<=0;full<=0;end
        else if(full && pop) begin head<=spill;full<=0;end
        else if(push && (!live || pop)) begin head<={chunks,data};live<=1;end
        else if(push) begin spill<={chunks,data};full<=1;end
        else if(pop) live<=0;
    end
endmodule

module neon_qc_column_channel #(parameter LOCAL_PIPE=0)(
    input wire clk,rst,in_valid,input wire [4:0] in_chunks,input wire [1791:0] in_data,
    output wire in_ready,input wire [3:0] release_words,input wire [27:0] requests,input wire [307:0] read_rows,
    output wire [27:0] returned,output wire [1791:0] values,output wire invalid_release
);
    wire accept,ring_ready;
    wire [4:0] count;
    wire [1791:0] column_data;
    wire [4:0] bank_chunks;wire [1791:0] bank_data;
    neon_qc_column_reorder #(.LOCAL_PIPE(LOCAL_PIPE)) permutation(clk,rst,in_valid,in_chunks,in_data,in_ready,accept,count,column_data);
    if(LOCAL_PIPE>=2) begin : decouple
        neon_qc267_ring_skid queue(clk,rst,count,column_data,accept,ring_ready,bank_chunks,bank_data);
    end else assign accept=ring_ready,bank_chunks=count,bank_data=column_data;
    neon_qc_cyclic_channel #(.HARD_OUTPUT(LOCAL_PIPE!=0)) ring(clk,rst,|bank_chunks,bank_chunks,bank_data,ring_ready,release_words,requests,read_rows,
                                returned,values,invalid_release);
endmodule

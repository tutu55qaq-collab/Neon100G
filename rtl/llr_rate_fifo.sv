// Four DP symbols per chunk, four signed four-bit LLRs per symbol.
module neon_llr_rotate #(parameter REVERSE=0) (
    input wire [28*64-1:0] x, input wire [4:0] amount, output wire [28*64-1:0] y
);
    wire [28*64-1:0] stage_data[0:5];
    assign stage_data[0]=x;
    for(genvar s=0;s<5;s=s+1) begin : stage
        for(genvar b=0;b<28;b=b+1) begin : bank
            localparam SRC=(28+b+(REVERSE ? (1<<s) : -(1<<s)))%28;
            assign stage_data[s+1][b*64+:64]=amount[s] ? stage_data[s][SRC*64+:64]
                                                       : stage_data[s][b*64+:64];
        end
    end
    assign y=stage_data[5];
endmodule

module neon_llr_rate_fifo #(parameter ROW_BITS=9, ULTRA_BANKS=16, PIPE_BANKS=0) (
    input wire clk,rst,
    input wire in_valid, input wire [4:0] in_chunks, input wire [28*64-1:0] in_data,
    output wire in_ready, input wire out_ready, output wire out_valid,
    output wire [4:0] out_chunks, output wire [26*64-1:0] out_data
);
    localparam DEPTH=1<<ROW_BITS, CAPACITY=28*DEPTH, COUNT_BITS=$clog2(CAPACITY+1);
    reg [4:0] write_bank,read_bank,response_bank;
    reg [ROW_BITS-1:0] write_row,read_row;
    reg [COUNT_BITS-1:0] resident;
    wire [4:0] requested=resident>=26 ? 5'd26 : resident[4:0];
    reg memory_valid;reg [4:0] memory_chunks;
    wire can_issue;
    wire [4:0] pop=(!rst && can_issue) ? requested : 5'd0;
    assign in_ready=!rst && in_chunks!=0 && in_chunks<=28 && resident<=CAPACITY-in_chunks;
    wire [4:0] push=(in_valid && in_ready) ? in_chunks : 5'd0;
    wire [5:0] next_w={1'b0,write_bank}+{1'b0,push};
    wire [5:0] next_r={1'b0,read_bank}+{1'b0,pop};
    wire [28*64-1:0] bank_inputs,bank_outputs;
    wire [27:0] write_enable,read_enable;
    neon_llr_rotate wr(in_data,write_bank,bank_inputs);
    if(PIPE_BANKS) begin : elastic_output
        // Latch bank outputs locally before the read rotation. A second
        // handshaken stage isolates rotation from downstream selection.
        reg banks_valid,aligned_valid;
        reg [28*64-1:0] bank_q;
        reg [26*64-1:0] aligned_q;
        reg [4:0] base_q,banks_chunks,aligned_chunks;
        wire take_aligned=!aligned_valid || out_ready;
        wire take_banks=!banks_valid || take_aligned;
        wire [28*64-1:0] rotated;
        assign can_issue=!memory_valid || take_banks;
        neon_llr_rotate #(.REVERSE(1)) rd(bank_q,base_q,rotated);
        always @(posedge clk) begin
            if(rst) begin banks_valid<=0;aligned_valid<=0;end
            else begin
                if(take_banks) begin
                    banks_valid<=memory_valid;
                    if(memory_valid) begin bank_q<=bank_outputs;base_q<=response_bank;banks_chunks<=memory_chunks;end
                end
                if(take_aligned) begin
                    aligned_valid<=banks_valid;
                    if(banks_valid) begin aligned_q<=rotated[26*64-1:0];aligned_chunks<=banks_chunks;end
                end
            end
        end
        assign out_valid=aligned_valid,out_chunks=aligned_chunks,out_data=aligned_q;
    end else begin : direct_output
        wire [28*64-1:0] rotated;
        neon_llr_rotate #(.REVERSE(1)) rd(bank_outputs,response_bank,rotated);
        assign can_issue=!memory_valid || out_ready;
        assign out_valid=memory_valid,out_chunks=memory_chunks,out_data=rotated[26*64-1:0];
    end

    for(genvar b=0;b<28;b=b+1) begin : banks
        wire w_wrap=(b<write_bank), r_wrap=(b<read_bank);
        wire [ROW_BITS-1:0] wa=write_row+w_wrap, ra=read_row+r_wrap;
        wire [5:0] w_index=(w_wrap ? b+28 : b)-write_bank;
        wire [5:0] r_index=(r_wrap ? b+28 : b)-read_bank;
        assign write_enable[b]=w_index<push,read_enable[b]=r_index<pop;
        reg [63:0] q;
        if(b<ULTRA_BANKS) begin : ultra
            (* ram_style="ultra" *) reg [63:0] mem[0:DEPTH-1];
            always @(posedge clk) begin
                if(write_enable[b]) mem[wa]<=bank_inputs[b*64+:64];
                if(read_enable[b]) q<=mem[ra];
            end
        end else begin : block_ram
            (* ram_style="block" *) reg [63:0] mem[0:DEPTH-1];
            always @(posedge clk) begin
                if(write_enable[b]) mem[wa]<=bank_inputs[b*64+:64];
                if(read_enable[b]) q<=mem[ra];
            end
        end
        assign bank_outputs[b*64+:64]=q;
    end

    always @(posedge clk) begin
        if(rst) begin
            write_bank<=0; read_bank<=0; write_row<=0; read_row<=0;
            resident<=0; response_bank<=0; memory_valid<=0; memory_chunks<=0;
        end else begin
            resident<=resident+push-pop;
            write_bank<=next_w>=28 ? next_w-28 : next_w;
            read_bank<=next_r>=28 ? next_r-28 : next_r;
            write_row<=write_row+(next_w>=28);
            read_row<=read_row+(next_r>=28);
            if(can_issue) begin
                response_bank<=read_bank; memory_chunks<=pop; memory_valid<=pop!=0;
            end
        end
    end
endmodule

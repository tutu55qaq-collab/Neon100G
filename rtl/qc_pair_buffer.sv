// Collect 0..26 incoming 64-bit chunks into aligned 32-chunk column pairs.
// Read pages are aligned. Only the write data rotates, and the write address
// and enable for each of the 32 banks depend on its own physical index.
module neon_qc_pair_buffer #(parameter INPUT_CHUNKS=26)(
    input wire clk,rst,iv,input wire [4:0] chunks,input wire [64*INPUT_CHUNKS-1:0] data,output wire ir,
    output wire ov,input wire ready,output wire [2047:0] pair_data
);
    reg [6:0] count;reg [5:0] write_pos;reg read_page;
    assign ov=!rst && count>=32;
    wire pop=ov && ready;
    wire [6:0] left=count-(pop?7'd32:7'd0);
    assign ir=!rst && left<=64-INPUT_CHUNKS;
    wire push=iv && ir;
    wire [2047:0] rotated[0:5];assign rotated[0]={{(64*(32-INPUT_CHUNKS)){1'b0}},data};
    for(genvar s=0;s<5;s=s+1) begin : rotate_stage
        for(genvar b=0;b<32;b=b+1) begin : select_chunk
            localparam SRC=(32+b-(1<<s))%32;
            assign rotated[s+1][64*b+:64]=write_pos[s]?rotated[s][64*SRC+:64]:rotated[s][64*b+:64];
        end
    end
    for(genvar b=0;b<32;b=b+1) begin : bank
        wire [4:0] distance=b-write_pos[4:0];
        wire page=write_pos[5]^(b<write_pos[4:0]);
        reg [63:0] first,second;
        always @(posedge clk) if(push && distance<chunks) begin
            if(page) second<=rotated[5][64*b+:64];else first<=rotated[5][64*b+:64];
        end
        assign pair_data[64*b+:64]=read_page?second:first;
    end
    always @(posedge clk) begin
        if(rst) begin count<=0;write_pos<=0;read_page<=0;end
        else begin
            count<=left+(push?chunks:5'd0);
            if(push) write_pos<=write_pos+chunks;
            if(pop) read_page<=!read_page;
        end
    end
endmodule

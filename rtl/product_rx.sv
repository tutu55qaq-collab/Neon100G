// Native WP2 path from bounded 112-DP LLR bursts through the front buffer to decoded words.
module neon_product_rx #(parameter SPAN=0)(
    input wire clk,rst,in_valid,input wire [4:0] in_chunks,input wire [1791:0] in_data,
    output wire in_ready,input wire out_ready,output wire out_valid,out_last,
    output wire [255:0] out_hard,output wire word_ok,used_channel_rectangle,output wire [2:0] iterations_used
);
    wire fifo_valid,fifo_ready,row_ready;
    wire [4:0] fifo_chunks; wire [1663:0] fifo_data;
    neon_llr_rate_fifo front(clk,rst,in_valid,in_chunks,in_data,in_ready,
                             fifo_ready,fifo_valid,fifo_chunks,fifo_data);
    // One chunk contains sixteen LLRs. A 42-chunk window covers a row plus a full FIFO response.
    reg [6:0] count;
    reg [2687:0] window_q;
    wire row_valid=count>=16;
    wire pop=row_valid && row_ready;
    wire [6:0] kept=count-(pop?7'd16:7'd0);
    assign fifo_ready=!rst && kept<=42-fifo_chunks;
    wire push=fifo_valid && fifo_ready;
    wire [2687:0] retained=pop ? window_q>>1024 : window_q;
    for(genvar i=0;i<42;i=i+1) begin : chunks
        wire [6:0] incoming=i-kept;
        always @(posedge clk) begin
            if(push && i>=kept && incoming<fifo_chunks)
                window_q[64*i+:64]<=fifo_data[64*incoming+:64];
            else if(pop) window_q[64*i+:64]<=retained[64*i+:64];
        end
    end
    always @(posedge clk) begin
        if(rst) count<=0;
        else count<=kept+(push?fifo_chunks:5'd0);
    end
    neon_product_decoder #(.SPAN(SPAN)) decoder(clk,rst,row_valid,window_q[1023:0],row_ready,
        out_ready,out_valid,out_last,out_hard,word_ok,used_channel_rectangle,iterations_used);
endmodule

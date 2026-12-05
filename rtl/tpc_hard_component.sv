module neon_tpc_hard_component(input wire clk,rst,in_valid,input wire [255:0] word_in,
                               output reg out_valid,output reg [255:0] word_out,output reg correctable);
    `include "rtl/bch256_math.svh"
    wire [16:0] s;
    for(genvar j=0;j<17;j=j+1) begin : check
        localparam [255:0] MASK=neon_check_mask(j);
        assign s[j]=^(word_in&MASK);
    end
    wire valid;wire [1:0] kind;wire [7:0] a,b;wire [255:0] delayed;
    neon_bch256_locator locator(clk,rst,in_valid,s[7:0],s[15:8],s[16],valid,kind,a,b);
    neon_vector_delay #(.WIDTH(256),.DEPTH(4)) align(clk,word_in,delayed);
    always @(posedge clk) begin
        out_valid<=valid && !rst;correctable<=kind!=0;
        word_out<=delayed^(kind>=2?(256'd1<<a):0)^(kind==3?(256'd1<<b):0);
    end
endmodule

// A zero-syndrome test over the received BCH word. Padding of the shortened
// constituent is zero at the matrix output. Each pipeline result carries its
// own last flag so bubbles caused by payload reads preserve the verdict.
module neon_qc_outer_probe(input wire clk,rst,iv,last,input wire [1022:0] hard,
                           output reg ov,out_last,output wire nonzero);
    `include "rtl/qc_outer_masks.svh"
    wire [1023:0] bits={1'b0,hard};
    wire [19:0] syndrome;
    for(genvar s=0;s<20;s=s+1) begin : check
        localparam [1023:0] MASK={1'b0,qc_bch_mask(s)};
        reg [31:0] a;reg [3:0] b;
        for(genvar i=0;i<32;i=i+1)
            always @(posedge clk) a[i]<=^(bits[32*i+:32]&MASK[32*i+:32]);
        for(genvar i=0;i<4;i=i+1) always @(posedge clk) b[i]<=^a[8*i+:8];
        assign syndrome[s]=^b;
    end
    assign nonzero=|syndrome;
    reg v,l;
    always @(posedge clk) begin
        if(rst) begin v<=0;ov<=0;end else begin v<=iv;ov<=v;end
        l<=last;out_last<=l;
    end
endmodule

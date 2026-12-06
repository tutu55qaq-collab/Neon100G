// Every bit index is an elaboration-time constant from the QC graph.
// A fixed delay aligns the staggered final updates of each lift column.
module neon_qc267_sign_column #(parameter DISTANCE=84,ROT=0,SHIFT=0,M=211)(
    input wire clk,capture,input wire [11:0] signs,output reg [767:0] snapshot);
    wire [767:0] selected;
    wire [DISTANCE-1:0] chain[0:11];
    for(genvar lane=0;lane<12;lane=lane+1) begin : tap
        reg [DISTANCE-1:0] delays;
        always @(posedge clk) delays<={delays[DISTANCE-2:0],signs[lane]};
        assign chain[lane]=delays;
    end
    for(genvar z=0;z<256;z=z+1) begin : natural_bit
        localparam IX=(M*((256+z-SHIFT)%256)+256-ROT)%256;
        localparam TICK=21*(IX/64)+((IX%64)==63 ? 20 : ((IX%64)/3));
        localparam ROLE=(IX%64)==63 ? 3 : (IX%64)%3;
        for(genvar j=0;j<3;j=j+1)
            assign selected[256*j+z]=chain[3*ROLE+j][DISTANCE-1-TICK];
    end
    always @(posedge clk) if(capture) snapshot<=selected;
endmodule

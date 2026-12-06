// A natural column contains position z=(c-30*q) mod 227 from outer block
// q, and a second position z+227 when it fits. Four columns therefore
// advance every constituent's exact GF state without gathering codewords.
module neon_qc267_column_probe(input wire clk,rst,take,input wire [5:0] quad,input wire [3:0] slot,
    input wire [1023:0] natural_bits,output reg valid,output reg [3:0] result_slot,output reg clean);
    wire [226:0] returned[0:3][0:1];
    reg [5:0] position[0:5];reg [3:0] tag[0:7];reg [7:0] live;
    always @(posedge clk) begin
        if(rst) live<=0;else live<={live[6:0],take};
        position[0]<=quad;tag[0]<=slot;
        for(integer d=1;d<6;d=d+1) position[d]<=position[d-1];
        for(integer d=1;d<8;d=d+1) tag[d]<=tag[d-1];
    end
    for(genvar s=0;s<4;s=s+1) for(genvar x=0;x<2;x=x+1) begin : column_permutation
        wire [226:0] moved[0:3];
        for(genvar z=0;z<227;z=z+1) begin
            localparam A=(z+s)%227;
            if(x==0) assign moved[0][z]=natural_bits[256*s+A];
            else if(A<29) assign moved[0][z]=natural_bits[256*s+227+A];
            else assign moved[0][z]=0;
            for(genvar d=0;d<3;d=d+1) begin : rotate
                localparam STEP=4<<(2*d);
                wire [5:0] shift;
                if(d==0) assign shift=quad;else assign shift=position[d-1];
                reg bit_q;
                always @(posedge clk) case(shift[2*d+:2])
                    0:bit_q<=moved[d][z];
                    1:bit_q<=moved[d][(z+STEP)%227];
                    2:bit_q<=moved[d][(z+2*STEP)%227];
                    3:bit_q<=moved[d][(z+3*STEP)%227];
                endcase
                assign moved[d+1][z]=bit_q;
            end
        end
        assign returned[s][x]=moved[3];
    end
    wire [56:0] nonzero;
    `include "rtl/qc267_column_equations.svh"
    reg [9:0] bad_groups;
    for(genvar g=0;g<10;g=g+1) begin
        localparam N=g==9?3:6;
        always @(posedge clk) bad_groups[g]<=|nonzero[6*g+:N];
    end
    reg last0,last1;
    always @(posedge clk) begin
        if(rst) begin last0<=0;last1<=0;valid<=0;end
        else begin last0<=live[5] && position[5]==56;last1<=last0;valid<=last1;end
        result_slot<=tag[7];clean<=!(|bad_groups);
    end
endmodule

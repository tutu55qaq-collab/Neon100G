// Eight natural-order slices form a lift column. Present 0..7,0..6.
// After the seventh delay every QC exponent selects a fixed shift tap.
module neon_qc267_syndrome(input wire clk,rst,start,sample_valid,input wire [8191:0] signs,
                           output wire finished,nonzero);
    `include "rtl/qc_matrix_geometry.svh"
    reg [3:0] sample_number;reg valid_a,valid_b,last_a,last_b,bad;
    wire [255:0] taps[0:255];
    for(genvar c=0;c<256;c=c+1) begin : column
        reg [223:0] prev;
        always @(posedge clk) if(sample_valid) prev<={prev[191:0],signs[32*c+:32]};
        assign taps[c]={prev,signs[32*c+:32]};
    end
    wire [927:0] all_checks;
    for(genvar r=0;r<29;r=r+1) begin : row
        for(genvar j=0;j<32;j=j+1) begin : lift
            wire [29:0] term;
            for(genvar e=0;e<30;e=e+1) begin : edge_term
                if(e<qc_check_degree(r)) begin
                    localparam C=qc_check_column(r,e),S=qc_check_shift(r,e);
                    localparam LAG=(15-(j+S)/32)%8;
                    assign term[e]=taps[C][32*LAG+(j+S)%32];
                end else assign term[e]=0;
            end
            reg [4:0] partial;reg reduced;
            for(genvar k=0;k<5;k=k+1) always @(posedge clk) partial[k]<=^term[6*k+:6];
            always @(posedge clk) reduced<=^partial;
            assign all_checks[32*r+j]=reduced;
        end
    end
    assign nonzero=bad || (|all_checks);
    assign finished=valid_b && last_b;
    always @(posedge clk) begin
        if(rst || start) begin sample_number<=0;valid_a<=0;valid_b<=0;bad<=0;last_a<=0;last_b<=0;end
        else begin
            if(sample_valid) sample_number<=sample_number+1'b1;
            valid_a<=sample_valid && sample_number>=7;valid_b<=valid_a;
            last_a<=sample_number==14;last_b<=last_a;
            if(valid_b) bad<=nonzero;
        end
    end
endmodule

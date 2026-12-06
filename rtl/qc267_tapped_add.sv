// Unused low taps see the same subtract bit on DI and carry-in. They
// forward it unchanged and use the dedicated XOR to form upper S bits
// before the six- or seven-bit message addition starts.
module neon_qc267_tapped_add #(parameter W=6)(input wire [W-1:0] value,
    input wire [2:0] first,second,input wire use_second,subtract,active,output wire [W-1:0] result);
    localparam P=8-W;
    wire [7:0] di,propagate,sums;
    for(genvar k=0;k<P;k=k+1) begin : spare
        assign di[k]=subtract;
        assign propagate[k]=value[W-P+k];
        assign propagate[P+W-P+k]=sums[k];
    end
    for(genvar k=0;k<W;k=k+1) assign di[P+k]=value[k];
    for(genvar k=0;k<3;k=k+1) begin : low
        LUT6 #(.INIT(64'h9996696666666666)) select_message(.I0(value[k]),.I1(subtract),.I2(use_second),
            .I3(first[k]),.I4(second[k]),.I5(active),.O(propagate[P+k]));
    end
    for(genvar k=3;k<W-P;k=k+2) begin : upper
        if(k+1<W-P) begin
            LUT6_2 #(.INIT(64'h3c3c3c3c5a5a5a5a)) pair(.I0(value[k]),.I1(value[k+1]),
                .I2(subtract),.I3(1'b0),.I4(1'b0),.I5(1'b1),.O5(propagate[P+k]),.O6(propagate[P+k+1]));
        end else assign propagate[P+k]=value[k]^subtract;
    end
    CARRY8 carry(.CI(subtract),.CI_TOP(1'b0),.DI(di),.S(propagate),.CO(),.O(sums));
    assign result=sums[P+:W];
endmodule

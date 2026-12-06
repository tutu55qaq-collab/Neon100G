// The second minimum is the smaller of the winning child's second value
// and the losing child's first value. Ties take the lower input index.
module neon_qc267_min_merge #(parameter LEAF=0)(
    input wire [10:0] a,b,output wire [10:0] ranked);
    wire [2:0] p=a[10:8],q=b[10:8];
    wire left=p<=q;
    wire [2:0] first,opponent,second;
    for(genvar i=0;i<3;i=i+1) begin : order_pair
        LUT6_2 #(.INIT(64'hcacacacaacacacac)) swap(.I0(p[i]),.I1(q[i]),.I2(left),
            .I3(1'b0),.I4(1'b0),.I5(1'b1),.O5(first[i]),.O6(opponent[i]));
    end
    if(LEAF) assign second=opponent;
    else begin : second_place
        wire [2:0] contender;
        LUT6_2 #(.INIT(64'hff00f0f0ccccaaaa)) select_pair(.I0(b[5]),.I1(a[5]),.I2(b[6]),.I3(a[6]),
            .I4(left),.I5(1'b1),.O5(contender[0]),.O6(contender[1]));
        assign contender[2]=left ? a[7] : b[7];
        function automatic [63:0] upper_minimum();
            reg [1:0] small_value;
            for(integer k=0;k<64;k=k+1) begin
                small_value=k[1:0]<k[3:2] ? k[1:0] : k[3:2];
                upper_minimum[k]=k[5] ? small_value[1] : small_value[0];
            end
        endfunction
        function automatic [63:0] low_minimum();
            for(integer k=0;k<64;k=k+1) low_minimum[k]=k[2:0]<k[5:3] ? k[0] : k[3];
        endfunction
        LUT6_2 #(.INIT(upper_minimum())) upper(.I0(contender[1]),.I1(contender[2]),.I2(opponent[1]),
            .I3(opponent[2]),.I4(1'b0),.I5(1'b1),.O5(second[1]),.O6(second[2]));
        LUT6 #(.INIT(low_minimum())) lower(.I0(contender[0]),.I1(contender[1]),.I2(contender[2]),
            .I3(opponent[0]),.I4(opponent[1]),.I5(opponent[2]),.O(second[0]));
    end
    assign ranked={first,second,left ? a[4:0] : b[4:0]};
endmodule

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

// Each pair of carry taps selects one of two independent bits. The even
// tap starts a fresh chain and the odd tap gates its result. Route the
// complete tree when evaluating this mapping, including slice feedthroughs.
module neon_qc267_carry_select #(parameter WIDTH=4)(
    input wire select_b,input wire [WIDTH-1:0] a,b,output wire [WIDTH-1:0] y);
    for(genvar n=0;n<(WIDTH+3)/4;n=n+1) begin : group
        wire [7:0] di,s,co;
        for(genvar i=0;i<4;i=i+1) begin : pick
            localparam K=4*n+i;
            if(K<WIDTH) begin
                assign di[2*i+:2]={a[K],b[K]};
                assign s[2*i+:2]={select_b,1'b0};
                assign y[K]=co[2*i+1];
            end else begin
                assign di[2*i+:2]=0;assign s[2*i+:2]=0;
            end
        end
        CARRY8 chain(.CI(1'b0),.CI_TOP(1'b0),.DI(di),.S(s),.CO(co),.O());
    end
endmodule

module neon_qc267_carry_merge #(parameter LEAF=0)(
    input wire [10:0] a,b,output wire [10:0] ranked);
    wire left=a[10:8]<=b[10:8];
    wire [2:0] small_value,opponent,second;
    wire [4:0] index;
    if(LEAF) begin : leaves
        neon_qc267_carry_select #(.WIDTH(6)) select_values(left,
            {b[10:8],a[10:8]},{a[10:8],b[10:8]},{small_value,opponent});
        assign index=left ? a[4:0] : b[4:0];
        assign second=opponent;
    end else begin : branch
        wire [2:0] contender;
        neon_qc267_carry_select #(.WIDTH(14)) select_children(left,
            {b[4:0],b[7:5],b[10:8],a[10:8]},
            {a[4:0],a[7:5],a[10:8],b[10:8]},{index,contender,small_value,opponent});
        assign second=contender<opponent ? contender : opponent;
    end
    assign ranked={small_value,second,index};
endmodule

// One lifted check per clock. A layer has 28 or 29 edges. Store two
// normalized magnitudes, the first minimum's index and one sign per edge.
module neon_qc_min_sum_lane #(parameter EXPLICIT_CARRY=0,THRESHOLD_MIN=0,POSTERIOR_CAP=0,SHARED_SIGNED=0,CARRY_RANK=0,parameter [28:0] CAP_EDGES={29{1'b1}},
    parameter [86:0] POST_WIDTHS={29{3'd7}},CAVITY_WIDTHS={29{3'd7}})(
    input wire clk,rst,in_valid,use_edge28,input wire [202:0] posterior_in,
    input wire [39:0] old_state,output reg out_valid,output wire [202:0] posterior_out,
    output reg [39:0] new_state
);
    // min(7, floor((3*abs(q)+2)/4)) is monotone. Applying it before the
    // minimum tree preserves every outgoing message, including tied minima.
    function automatic [2:0] normalized(input signed [6:0] x);
        case(x)
            0:normalized=0;
            1,-1:normalized=1;
            2,-2,3,-3:normalized=2;
            4,-4:normalized=3;
            5,-5:normalized=4;
            6,-6,7,-7:normalized=5;
            8,-8:normalized=6;
            default:normalized=7;
        endcase
    endfunction
    function automatic [31:0] local_magnitude_table(input integer bit_number);
        reg [2:0] entry;
        begin
            for(integer k=0;k<32;k=k+1) begin
                entry=normalized({{2{k[4]}},k[4:0]});
                local_magnitude_table[k]=entry[bit_number];
            end
        end
    endfunction
    function automatic [63:0] six_bit_rank(input integer bit_number);
        reg [2:0] entry;
        for(integer k=0;k<64;k=k+1) begin
            entry=normalized({k[5],k[5:0]});
            six_bit_rank[k]=entry[bit_number];
        end
    endfunction
    wire [202:0] cavities;
    wire [28:0] negative;
    wire [10:0] tree[1:63];
    // A check has only two possible magnitudes. Their four signed
    // forms can be shared by all edges before each posterior adder.
    function automatic [15:0] signed_choices(input [2:0] m1,m2);
        reg signed [3:0] first,second;
        begin
            first=$signed({1'b0,m1});second=$signed({1'b0,m2});
            signed_choices={-second,second,-first,first};
        end
    endfunction
    wire [15:0] old_choices=signed_choices(old_state[2:0],old_state[5:3]);
    wire [15:0] new_choices=signed_choices(tree[1][10:8],tree[1][7:5]);
    reg use_q,use_normal;
    always @(posedge clk) begin use_q<=use_edge28;use_normal<=use_q;end
    for(genvar e=0;e<29;e=e+1) begin : read_edge
        localparam integer W=POSTERIOR_CAP==31?(CAP_EDGES[e]?7:6):CAVITY_WIDTHS[3*e+:3];
        wire signed [6:0] old_post=POSTERIOR_CAP==31?$signed({posterior_in[7*e+5],posterior_in[7*e+:6]}):$signed(posterior_in[7*e+:7]);
        wire active=e<28 || use_edge28;
        wire [2:0] old_m=old_state[10:6]==e?old_state[5:3]:old_state[2:0];
        wire signed [6:0] m=$signed({4'd0,old_m});
        reg signed [W-1:0] narrow_cavity;
        wire signed [6:0] cavity={{(7-W){narrow_cavity[W-1]}},narrow_cavity};
        reg [2:0] magnitude;reg signbit;
        if(SHARED_SIGNED) begin
            wire [1:0] pick={old_state[10:6]==e,!old_state[11+e]};
            wire signed [3:0] adjustment=old_choices[4*pick+:4];
            always @(posedge clk) narrow_cavity<=old_post+(active?adjustment:4'sd0);
        end else if(EXPLICIT_CARRY==3) begin
            wire [W-1:0] difference;
            neon_qc_selected_add #(.W(W)) subtract(old_post[W-1:0],old_state[2:0],old_state[5:3],
                old_state[10:6]==e,!old_state[11+e],active,difference);
            always @(posedge clk) narrow_cavity<=difference;
        end else if(EXPLICIT_CARRY) begin
            wire [W-1:0] difference;
            neon_qc_mag_add #(.WIDTH(W)) subtract(old_post[W-1:0],active?old_m:3'd0,!old_state[11+e],difference);
            always @(posedge clk) narrow_cavity<=difference;
        end else begin
            always @(posedge clk) narrow_cavity<=old_post+(active?(old_state[11+e]?m:-m):7'sd0);
        end
        if(EXPLICIT_CARRY==3) begin : six_input_magnitude
            // A six-bit posterior minus a signed magnitude is in [-38,38].
            // Values outside the six-bit signed interval wrap into the
            // saturated magnitude bin at the opposite end.
            wire [2:0] rank;
            for(genvar k=0;k<3;k=k+1) begin : rank_bit
                LUT6 #(.INIT(six_bit_rank(k))) lookup(.I0(cavity[0]),.I1(cavity[1]),.I2(cavity[2]),
                    .I3(cavity[3]),.I4(cavity[4]),.I5(cavity[5]),.O(rank[k]));
            end
            always @(posedge clk) magnitude<=e<28 || use_q?rank:3'd7;
        end else if(EXPLICIT_CARRY==2) begin : local_magnitude
            // Outside the sign-extended five-bit interval the normalized
            // magnitude is always seven. Each output then fits one LUT6.
            wire outside=(cavity[6]!=cavity[4]) || (cavity[5]!=cavity[4]) || (e==28 && !use_q);
            wire [2:0] code;
            for(genvar k=0;k<3;k=k+1) begin
                LUT6 #(.INIT({32'hffffffff,local_magnitude_table(k)})) rank(
                    .I0(cavity[0]),.I1(cavity[1]),.I2(cavity[2]),.I3(cavity[3]),.I4(cavity[4]),.I5(outside),.O(code[k]));
            end
            always @(posedge clk) magnitude<=code;
        end else always @(posedge clk) magnitude<=e<28 || use_q?normalized(cavity):3'd7;
        always @(posedge clk) signbit<=(e<28 || use_q) && cavity[6];
        assign cavities[7*e+:7]=cavity;
        assign negative[e]=signbit;
        assign tree[32+e]={magnitude,3'd7,e[4:0]};
    end
    for(genvar e=29;e<32;e=e+1) assign tree[32+e]={3'd7,3'd7,e[4:0]};
    if(!THRESHOLD_MIN) for(genvar level=0;level<5;level=level+1) begin : reduce
        localparam COUNT=16>>level;
        for(genvar n=COUNT;n<2*COUNT;n=n+1) begin : pair
            wire [10:0] a=tree[2*n],b=tree[2*n+1];
            wire [10:0] combined;
            if(CARRY_RANK) begin : dedicated_select
                neon_qc267_carry_merge #(.LEAF(level==0)) merge_node(a,b,combined);
            end else begin : compare_values
                wire left=a[10:8]<=b[10:8];
                wire [2:0] second_left=a[7:5]<b[10:8]?a[7:5]:b[10:8];
                wire [2:0] second_right=b[7:5]<a[10:8]?b[7:5]:a[10:8];
                assign combined=left?{a[10:8],second_left,a[4:0]}:{b[10:8],second_right,b[4:0]};
            end
            if(level%2==0) begin
                reg [10:0] saved;always @(posedge clk) saved<=combined;
                assign tree[n]=saved;
            end else assign tree[n]=combined;
        end
    end else begin : threshold_minima
        wire [86:0] magnitudes;
        for(genvar e=0;e<29;e=e+1) assign magnitudes[3*e+:3]=tree[32+e][10:8];
        neon_qc_rank_threshold ranks(clk,magnitudes,tree[1]);
    end
    wire [202:0] final_q;wire active28;wire [28:0] final_negative;wire parity;
    neon_qc_delay #(.WIDTH(203),.DEPTH(4)) q_delay(clk,cavities,final_q);
    neon_qc_delay #(.WIDTH(31),.DEPTH(3)) sign_delay(
        clk,{use_normal,^negative,negative},{active28,parity,final_negative});
    wire [28:0] out_signs;
    for(genvar e=0;e<29;e=e+1) begin : write_edge
        localparam integer W=POSTERIOR_CAP==31?6:POST_WIDTHS[3*e+:3];
        wire active=e<28 || active28;
        wire [2:0] magnitude=tree[1][4:0]==e?tree[1][7:5]:tree[1][10:8];
        wire signed [6:0] m=$signed({4'd0,magnitude});
        assign out_signs[e]=active && (parity^final_negative[e]);
        wire [1:0] pick={tree[1][4:0]==e,out_signs[e]};
        wire signed [3:0] shared_value=new_choices[4*pick+:4];
        wire signed [6:0] correction=SHARED_SIGNED?$signed(shared_value):(out_signs[e]?-m:m);
        reg signed [W-1:0] next_value;
        if(POSTERIOR_CAP==31 && CAP_EDGES[e]) begin : six_bit_limit
            // The true sum is in [-45,+45]. Its top two bits distinguish
            // positive and negative overflow. Handle -32 symmetrically.
            wire signed [6:0] sum;
            if(EXPLICIT_CARRY==3) begin : selected_carry
                neon_qc_selected_add #(.W(7)) add_message(final_q[7*e+:7],tree[1][10:8],tree[1][7:5],
                    tree[1][4:0]==e,out_signs[e],active,sum);
            end else if(EXPLICIT_CARRY) begin : clamped_carry
                neon_qc_mag_add #(.WIDTH(7)) add_message(final_q[7*e+:7],active?magnitude:3'd0,out_signs[e],sum);
            end else assign sum=$signed(final_q[7*e+:7])+(active?correction:7'sd0);
            wire hi=!sum[6] && sum[5],lo=sum[6] && !sum[5];
            wire bottom=sum[6] && !(|sum[4:0]);
            always @(posedge clk) next_value<={sum[6],({4{hi}}|sum[4:1])&{4{!lo}},hi|lo|bottom|sum[0]};
        end else if(POSTERIOR_CAP!=0 && POSTERIOR_CAP!=31) begin : limited_writeback
            wire signed [7:0] sum=$signed(final_q[7*e+:7])+(active?correction:7'sd0);
            always @(posedge clk) begin
                if(sum>POSTERIOR_CAP) next_value<=POSTERIOR_CAP;
                else if(sum< -POSTERIOR_CAP) next_value<= -POSTERIOR_CAP;
                else next_value<=sum;
            end
        end else if(EXPLICIT_CARRY==3) begin
            wire [W-1:0] sum;
            neon_qc_selected_add #(.W(W)) add_message(final_q[7*e+:W],tree[1][10:8],tree[1][7:5],
                tree[1][4:0]==e,out_signs[e],active,sum);
            always @(posedge clk) next_value<=sum;
        end else if(EXPLICIT_CARRY) begin
            wire [W-1:0] sum;
            neon_qc_mag_add #(.WIDTH(W)) add_message(final_q[7*e+:W],active?magnitude:3'd0,out_signs[e],sum);
            always @(posedge clk) next_value<=sum;
        end else begin
            always @(posedge clk) next_value<=$signed(final_q[7*e+:7])+(active?correction:7'sd0);
        end
        assign posterior_out[7*e+:7]={{(7-W){next_value[W-1]}},next_value};
    end
    reg [4:0] valid;
    always @(posedge clk) begin
        new_state<={out_signs,tree[1][4:0],tree[1][7:5],tree[1][10:8]};
        if(rst) begin valid<=0;out_valid<=0;end
        else begin valid<={valid[3:0],in_valid};out_valid<=valid[4];end
    end
endmodule

// For each of the seven non-saturating thresholds count zero, one or at
// least two qualifying magnitudes. These are sufficient to recover both
// order statistics. Carry the magnitudes through the two count stages so
// the original edge order breaks ties exactly as in the comparison tree.
module neon_qc_rank_threshold(input wire clk,input wire [86:0] magnitudes,output reg [10:0] ranked);
    function automatic [63:0] at_least_two;
        integer k;
        begin
            for(k=0;k<64;k=k+1) at_least_two[k]=(k & (k-1))!=0;
        end
    endfunction
    localparam [63:0] TWO=at_least_two();
    wire [6:0] any_hit,two_hits;
    for(genvar t=0;t<7;t=t+1) begin : threshold
        wire [29:0] hit;assign hit[29]=0;
        for(genvar e=0;e<29;e=e+1) assign hit[e]=magnitudes[3*e+:3]<=t;
        reg [4:0] group_hit,group_two;
        for(genvar g=0;g<5;g=g+1) begin : group_count
            wire [5:0] x=hit[6*g+:6];wire multiple;
            LUT6 #(.INIT(TWO)) count(.I0(x[0]),.I1(x[1]),.I2(x[2]),.I3(x[3]),.I4(x[4]),.I5(x[5]),.O(multiple));
            always @(posedge clk) begin group_hit[g]<=|x;group_two[g]<=multiple;end
        end
        wire two_groups;
        LUT6 #(.INIT(TWO)) count_groups(.I0(group_hit[0]),.I1(group_hit[1]),.I2(group_hit[2]),
                                       .I3(group_hit[3]),.I4(group_hit[4]),.I5(1'b0),.O(two_groups));
        assign any_hit[t]=|group_hit;
        assign two_hits[t]=two_groups || (|group_two);
    end
    function automatic [2:0] quantile(input [6:0] hits);
        begin
            quantile=7;
            for(integer k=6;k>=0;k=k-1) if(hits[k]) quantile=k;
        end
    endfunction
    reg [2:0] lo,hi;
    always @(posedge clk) begin lo<=quantile(any_hit);hi<=quantile(two_hits);end
    wire [86:0] delayed;
    neon_qc_delay #(.WIDTH(87),.DEPTH(2)) keep_magnitudes(clk,magnitudes,delayed);
    wire [28:0] is_first;
    for(genvar e=0;e<29;e=e+1) assign is_first[e]=delayed[3*e+:3]==lo;
    reg [4:0] index;
    always @* begin
        index=0;
        for(integer k=28;k>=0;k=k-1) if(is_first[k]) index=k;
    end
    always @(posedge clk) ranked<={lo,hi,index};
endmodule

// Fuse sign, conditional complement and the carry-in of a signed-magnitude update.
module neon_qc_mag_add #(parameter WIDTH=7)(input wire [WIDTH-1:0] value,input wire [2:0] magnitude,input wire subtract,
                       output wire [WIDTH-1:0] result);
    wire [WIDTH-1:0] propagate=value^{{(WIDTH-3){1'b0}},magnitude}^{WIDTH{subtract}};
    wire [7:0] sum;
    CARRY8 carry(.CI(subtract),.CI_TOP(1'b0),.DI({{(8-WIDTH){1'b0}},value}),.S({{(8-WIDTH){1'b0}},propagate}),.O(sum),.CO());
    assign result=sum[WIDTH-1:0];
endmodule

// Each low carry-propagate LUT incorporates the minimum selector, sign,
// enabled magnitude and data bit. Two upper sign XORs share a LUT6_2.
module neon_qc_selected_add #(parameter W=7)(input wire [W-1:0] value,
    input wire [2:0] first,second,input wire use_second,subtract,active,output wire [W-1:0] result);
    wire [W-1:0] select_bits;
    for(genvar k=0;k<3;k=k+1) begin : low
        LUT6 #(.INIT(64'h9996696666666666)) propagate(.I0(value[k]),.I1(subtract),.I2(use_second),
            .I3(first[k]),.I4(second[k]),.I5(active),.O(select_bits[k]));
    end
    for(genvar k=3;k<W;k=k+2) begin : high
        if(k+1<W) begin
            LUT6_2 #(.INIT(64'h3c3c3c3c5a5a5a5a)) propagate(.I0(value[k]),.I1(value[k+1]),
                .I2(subtract),.I3(1'b0),.I4(1'b0),.I5(1'b1),.O5(select_bits[k]),.O6(select_bits[k+1]));
        end else assign select_bits[k]=value[k]^subtract;
    end
    wire [7:0] sum;
    CARRY8 carry(.CI(subtract),.CI_TOP(1'b0),.DI({{(8-W){1'b0}},value}),.S({{(8-W){1'b0}},select_bits}),.O(sum),.CO());
    assign result=sum[W-1:0];
endmodule

module neon_qc_delay #(parameter WIDTH=1,DEPTH=1)(input wire clk,input wire [WIDTH-1:0] d,output wire [WIDTH-1:0] q);
    (* shreg_extract="no" *) reg [WIDTH-1:0] pipe[0:DEPTH-1];
    always @(posedge clk) begin
        pipe[0]<=d;
        for(integer k=1;k<DEPTH;k=k+1) pipe[k]<=pipe[k-1];
    end
    assign q=pipe[DEPTH-1];
endmodule

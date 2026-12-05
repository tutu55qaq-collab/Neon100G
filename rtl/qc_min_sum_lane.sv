// One lifted check per clock. A layer has 28 or 29 edges. Store two
// normalized magnitudes, the first minimum's index and one sign per edge.
module neon_qc_min_sum_lane #(parameter EXPLICIT_CARRY=0)(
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
    wire [202:0] cavities;
    wire [28:0] negative;
    wire [10:0] tree[1:63];
    reg use_q,use_normal;
    always @(posedge clk) begin use_q<=use_edge28;use_normal<=use_q;end
    for(genvar e=0;e<29;e=e+1) begin : read_edge
        wire active=e<28 || use_edge28;
        wire [2:0] old_m=old_state[10:6]==e?old_state[5:3]:old_state[2:0];
        wire signed [6:0] m=$signed({4'd0,old_m});
        reg signed [6:0] cavity;
        reg [2:0] magnitude;reg signbit;
        if(EXPLICIT_CARRY) begin
            wire [6:0] difference;
            neon_qc_mag_add subtract(posterior_in[7*e+:7],active?old_m:3'd0,!old_state[11+e],difference);
            always @(posedge clk) cavity<=difference;
        end else begin
            always @(posedge clk) cavity<=$signed(posterior_in[7*e+:7])+(active?(old_state[11+e]?m:-m):7'sd0);
        end
        always @(posedge clk) begin
            magnitude<=e<28 || use_q?normalized(cavity):3'd7;
            signbit<=(e<28 || use_q) && cavity[6];
        end
        assign cavities[7*e+:7]=cavity;
        assign negative[e]=signbit;
        assign tree[32+e]={magnitude,3'd7,e[4:0]};
    end
    for(genvar e=29;e<32;e=e+1) assign tree[32+e]={3'd7,3'd7,e[4:0]};
    for(genvar level=0;level<5;level=level+1) begin : reduce
        localparam COUNT=16>>level;
        for(genvar n=COUNT;n<2*COUNT;n=n+1) begin : pair
            wire [10:0] a=tree[2*n],b=tree[2*n+1];
            wire left=a[10:8]<=b[10:8];
            wire [2:0] second_left=a[7:5]<b[10:8]?a[7:5]:b[10:8];
            wire [2:0] second_right=b[7:5]<a[10:8]?b[7:5]:a[10:8];
            wire [10:0] combined=left?{a[10:8],second_left,a[4:0]}:{b[10:8],second_right,b[4:0]};
            if(level%2==0) begin
                reg [10:0] saved;always @(posedge clk) saved<=combined;
                assign tree[n]=saved;
            end else assign tree[n]=combined;
        end
    end
    wire [202:0] final_q;wire active28;wire [28:0] final_negative;wire parity;
    neon_qc_delay #(.WIDTH(203),.DEPTH(4)) q_delay(clk,cavities,final_q);
    neon_qc_delay #(.WIDTH(31),.DEPTH(3)) sign_delay(
        clk,{use_normal,^negative,negative},{active28,parity,final_negative});
    wire [28:0] out_signs;
    for(genvar e=0;e<29;e=e+1) begin : write_edge
        wire active=e<28 || active28;
        wire [2:0] magnitude=tree[1][4:0]==e?tree[1][7:5]:tree[1][10:8];
        wire signed [6:0] m=$signed({4'd0,magnitude});
        assign out_signs[e]=active && (parity^final_negative[e]);
        reg signed [6:0] next_value;
        if(EXPLICIT_CARRY) begin
            wire [6:0] sum;
            neon_qc_mag_add add_message(final_q[7*e+:7],active?magnitude:3'd0,out_signs[e],sum);
            always @(posedge clk) next_value<=sum;
        end else begin
            always @(posedge clk) next_value<=$signed(final_q[7*e+:7])+(active?(out_signs[e]?-m:m):7'sd0);
        end
        assign posterior_out[7*e+:7]=next_value;
    end
    reg [4:0] valid;
    always @(posedge clk) begin
        new_state<={out_signs,tree[1][4:0],tree[1][7:5],tree[1][10:8]};
        if(rst) begin valid<=0;out_valid<=0;end
        else begin valid<={valid[3:0],in_valid};out_valid<=valid[4];end
    end
endmodule

// Fuse sign, conditional complement and the carry-in of a signed-magnitude update.
module neon_qc_mag_add(input wire [6:0] value,input wire [2:0] magnitude,input wire subtract,
                       output wire [6:0] result);
    wire [6:0] propagate=value^{4'b0,magnitude}^{7{subtract}};
    wire [7:0] sum;
    CARRY8 carry(.CI(subtract),.CI_TOP(1'b0),.DI({1'b0,value}),.S({1'b0,propagate}),.O(sum),.CO());
    assign result=sum[6:0];
endmodule

module neon_qc_delay #(parameter WIDTH=1,DEPTH=1)(input wire clk,input wire [WIDTH-1:0] d,output wire [WIDTH-1:0] q);
    (* shreg_extract="no" *) reg [WIDTH-1:0] pipe[0:DEPTH-1];
    always @(posedge clk) begin
        pipe[0]<=d;
        for(integer k=1;k<DEPTH;k=k+1) pipe[k]<=pipe[k-1];
    end
    assign q=pipe[DEPTH-1];
endmodule

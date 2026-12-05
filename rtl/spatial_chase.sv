// Pipelined exact alternatives for measuring the area of one component per clock.
module neon_weak_list #(parameter BASE=0,SIZE=256,LIST_WIDTH=8)(
    input wire clk,input wire [SIZE*4-1:0] llr,input wire [7:0] tie_start,
    output reg [LIST_WIDTH*13-1:0] ordered
);
    if(SIZE==1) begin : position
        wire [2:0] mag=llr[3]?-llr:llr;
        always @(posedge clk) ordered<={{(LIST_WIDTH-1){13'h1fff}},1'b0,mag,(BASE<tie_start),BASE[7:0]};
    end else begin : split
        wire [LIST_WIDTH*13-1:0] a,b;
        neon_weak_list #(.BASE(BASE),.SIZE(SIZE/2),.LIST_WIDTH(LIST_WIDTH)) left(clk,llr[0+:SIZE*2],tie_start,a);
        neon_weak_list #(.BASE(BASE+SIZE/2),.SIZE(SIZE/2),.LIST_WIDTH(LIST_WIDTH)) right(clk,llr[SIZE*2+:SIZE*2],tie_start,b);
        localparam LOG=$clog2(LIST_WIDTH);
        wire [LIST_WIDTH*13-1:0] merge[0:LOG];
        for(genvar i=0;i<LIST_WIDTH;i=i+1) begin : lower_half
            wire [12:0] x=a[13*i+:13], y=b[13*(LIST_WIDTH-1-i)+:13];
            assign merge[0][13*i+:13]=x<=y?x:y;
        end
        for(genvar s=0;s<LOG;s=s+1) begin : bitonic
            localparam STRIDE=LIST_WIDTH>>(s+1);
            for(genvar i=0;i<LIST_WIDTH;i=i+1) begin : compare_pair
                wire [12:0] x=merge[s][13*i+:13], y=merge[s][13*(i^STRIDE)+:13];
                assign merge[s+1][13*i+:13]=((i&STRIDE)==0) ? (x<=y?x:y) : (x>=y?x:y);
            end
        end
        always @(posedge clk) ordered<=merge[LOG];
    end
endmodule

module neon_vector_delay #(parameter WIDTH=1,DEPTH=1)(input wire clk,input wire [WIDTH-1:0] d,output wire [WIDTH-1:0] q);
    reg [WIDTH-1:0] pipe[0:DEPTH-1];
    always @(posedge clk) begin
        pipe[0]<=d;
        for(integer i=1;i<DEPTH;i=i+1) pipe[i]<=pipe[i-1];
    end
    assign q=pipe[DEPTH-1];
endmodule

module neon_rival_merge(input wire clk,input wire [5:0] ca,cb,input wire [255:0] ma,mb,
    input wire [1535:0] ra,rb,output reg [5:0] cost,output reg [255:0] mask,output reg [1535:0] rival);
    wire left_wins=ca<=cb;
    wire [5:0] loser=left_wins?cb:ca;
    always @(posedge clk) begin cost<=left_wins?ca:cb; mask<=left_wins?ma:mb; end
    for(genvar i=0;i<256;i=i+1) begin : bit_rival
        wire [5:0] a=ra[6*i+:6],b=rb[6*i+:6],m=a<=b?a:b;
        // When winner bits differ, the other subtree's best is cheaper than any rival in it.
        always @(posedge clk) rival[6*i+:6]<=ma[i]!=mb[i] && loser<m ? loser : m;
    end
endmodule

module neon_spatial_chase #(parameter WEAK=3,BOUNDED_VOTE=0,RANKED=0,HISTOGRAM=0)(
    input wire clk,rst,in_valid,input wire [1023:0] llr,input wire [7:0] tie_start,
    input wire [1:0] iteration,output reg out_valid,output reg [255:0] hard,output reg [1023:0] ext
);
    `include "rtl/bch256_math.svh"
    `include "rtl/bch256_softvote.svh"
    localparam N=1<<WEAK,LIST_WIDTH=WEAK>4?8:4;
    wire [16:0] tags[0:255];
    wire [255:0] sg;
    for(genvar i=0;i<256;i=i+1) begin : input_bits
        assign tags[i]=neon_tag(i); assign sg[i]=llr[4*i+3];
    end
    wire [16:0] syn;
    for(genvar k=0;k<17;k=k+1) begin : check_bit
        localparam [255:0] MASK=neon_check_mask(k);
        assign syn[k]=^(sg&MASK);
    end
    wire [LIST_WIDTH*13-1:0] weakest;
    localparam ORDER_DELAY=HISTOGRAM?14:9;
    if(HISTOGRAM) begin : classify_by_magnitude
        wire [77:0] selected;
        neon_weak_histogram order(clk,llr,tie_start,selected);
        assign weakest={{(LIST_WIDTH*13-78){1'b1}},selected};
    end else begin : sort_by_key
        neon_weak_list #(.LIST_WIDTH(LIST_WIDTH)) order(clk,llr,tie_start,weakest);
    end
    wire [1023:0] sorted_llr,score_llr;
    wire [16:0] sorted_syn;
    wire [1:0] sorted_iter,score_iter;
    neon_vector_delay #(.WIDTH(1043),.DEPTH(ORDER_DELAY)) align_order(clk,{llr,syn,iteration},{sorted_llr,sorted_syn,sorted_iter});
    reg [ORDER_DELAY-1:0] order_valid;
    always @(posedge clk) if(rst) order_valid<=0; else order_valid<={order_valid[ORDER_DELAY-2:0],in_valid};
    wire [WEAK*13-1:0] score_weak;
    neon_vector_delay #(.WIDTH(1026+WEAK*13),.DEPTH(5)) align_pair(clk,
        {sorted_llr,sorted_iter,weakest[WEAK*13-1:0]},{score_llr,score_iter,score_weak});
    wire [16:0] weak_tag[0:WEAK-1];
    wire [255:0] weak_one[0:WEAK-1];
    for(genvar i=0;i<WEAK;i=i+1) begin : chosen
        assign weak_tag[i]=tags[weakest[13*i+:8]];
        assign weak_one[i]=256'd1<<score_weak[13*i+:8];
    end
    wire [1:0] kind[0:N-1]; wire [15:0] roots[0:N-1];
    wire [N/2-1:0] pair_valid;
    for(genvar p=0;p<N/2;p=p+1) begin : pair_lane
        wire [16:0] steps[0:WEAK-1];
        assign steps[0]=sorted_syn;
        for(genvar j=1;j<WEAK;j=j+1)
            assign steps[j]=steps[j-1]^(((p>>(j-1))&1)?weak_tag[j]:17'd0);
        neon_bch256_chase_pair pair_core(clk,rst,order_valid[ORDER_DELAY-1],steps[WEAK-1][16],
            steps[WEAK-1][15:0],weak_tag[0][15:0],pair_valid[p],
            kind[2*p],kind[2*p+1],roots[2*p],roots[2*p+1]);
    end
    wire [5:0] costs[1:2*N-1]; wire [255:0] masks[1:2*N-1]; wire [1535:0] rivals[1:2*N-1];
    localparam DESC=24+WEAK, SORT_STAGES=WEAK*(WEAK+1)/2;
    localparam DECISION_DELAY=1+(RANKED?(SORT_STAGES+(WEAK+1)/2):WEAK);
    wire [N*DESC-1:0] descriptors;
    function automatic [2:0] mag(input [3:0] v);
        mag=v[3]?-v:v;
    endfunction
    for(genvar c=0;c<N;c=c+1) begin : candidate
        wire [7:0] a=roots[c][15:8],b=roots[c][7:0];
        wire [2:0] va=mag(score_llr[4*a+:4]),vb=mag(score_llr[4*b+:4]);
        wire [255:0] selected[0:WEAK]; wire [5:0] weights[0:WEAK];
        wire [WEAK-1:0] match_a,match_b;
        assign selected[0]=0; assign weights[0]=0;
        for(genvar j=0;j<WEAK;j=j+1) begin : subset
            localparam USE=(c>>j)&1;
            assign selected[j+1]=selected[j]|(USE?weak_one[j]:256'd0);
            assign weights[j+1]=weights[j]+(USE?score_weak[13*j+9+:3]:3'd0);
            assign match_a[j]=USE && a==score_weak[13*j+:8];
            assign match_b[j]=USE && b==score_weak[13*j+:8];
        end
        wire [5:0] first_cost=(|match_a)?weights[WEAK]-va:weights[WEAK]+va;
        wire [5:0] both_cost=(|match_b)?first_cost-vb:first_cost+vb;
        reg [5:0] leaf_cost; reg [255:0] leaf_mask;
        always @(posedge clk) begin
            case(kind[c])
                1:leaf_cost<=weights[WEAK];2:leaf_cost<=first_cost;3:leaf_cost<=both_cost;default:leaf_cost<=63;
            endcase
            leaf_mask<=selected[WEAK]^(kind[c]>=2?(256'd1<<a):0)^(kind[c]==3?(256'd1<<b):0);
        end
        assign costs[N+c]=leaf_cost;assign masks[N+c]=leaf_mask;assign rivals[N+c]={256{6'd63}};
        if(RANKED) begin : description
            reg [17:0] repair;
            always @(posedge clk) repair<={kind[c],roots[c]};
            assign descriptors[DESC*c+:DESC]={leaf_cost,c[WEAK-1:0],repair};
        end
    end
    if(RANKED) begin : ranked_reduction
        reg [8*WEAK-1:0] selected;
        for(genvar j=0;j<WEAK;j=j+1) begin : positions
            always @(posedge clk) selected[8*j+:8]<=score_weak[13*j+:8];
        end
        neon_ranked_rivals #(.WEAK(WEAK)) reduction(clk,descriptors,selected,costs[1],masks[1],rivals[1]);
    end else for(genvar n=1;n<N;n=n+1) begin : reduce_node
        neon_rival_merge merge(clk,costs[2*n],costs[2*n+1],masks[2*n],masks[2*n+1],
            rivals[2*n],rivals[2*n+1],costs[n],masks[n],rivals[n]);
    end
    wire [1023:0] final_llr;wire [1:0] final_iter;
    neon_vector_delay #(.WIDTH(1026),.DEPTH(DECISION_DELAY)) align_decision(clk,{score_llr,score_iter},{final_llr,final_iter});
    reg [DECISION_DELAY-1:0] valid_pipe;
    always @(posedge clk) begin
        if(rst) begin valid_pipe<=0;out_valid<=0;end
        else begin valid_pipe<={valid_pipe[DECISION_DELAY-2:0],pair_valid[0]};out_valid<=valid_pipe[DECISION_DELAY-1];end
    end
    for(genvar i=0;i<256;i=i+1) begin : decision
        wire [3:0] v=final_llr[4*i+:4]; wire neg=v[3]^(costs[1]!=63 && masks[1][i]);
        wire [5:0] alt=rivals[1][6*i+:6];
        always @(posedge clk) hard[i]<=neg;
        if(BOUNDED_VOTE) begin : bounded
            always @(posedge clk) ext[4*i+:4]<=neon_bounded_vote(alt,costs[1],neg,v,final_iter);
        end else begin : original
            integer distance,vote;
            always @* begin
                distance=int'(alt)-int'(costs[1]);
                vote=(neg?-distance:distance)-$signed(v);
                vote=(vote+(vote>0?1:-1))/2;
                if(alt==63) begin vote=int'(final_iter)+1; if(neg) vote=-vote; end
                if(costs[1]==63) vote=0;
            end
            always @(posedge clk) ext[4*i+:4]<=vote>7?4'h7:vote< -7?4'h9:vote[3:0];
        end
    end
endmodule

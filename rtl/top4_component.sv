// Keep the four least (metric, original test order) descriptors. Both inputs
// are sorted. Cross-pair minima are bitonic and require two more compare stages.
module neon_top4_merge(input wire clk,input wire [143:0] a,b,output wire [143:0] winners);
    wire [35:0] cross_min[0:3],middle[0:3];
    for(genvar i=0;i<4;i=i+1) begin : cross_pair
        wire [35:0] x=a[36*i+:36],y=b[36*(3-i)+:36];
        reg [35:0] m;
        always @(posedge clk) m<=x[35:24]<=y[35:24]?x:y;
        assign cross_min[i]=m;
    end
    for(genvar h=0;h<2;h=h+1) begin : stride_two
        wire [35:0] x=cross_min[h],y=cross_min[h+2];
        reg [35:0] lo,hi;
        always @(posedge clk) begin
            lo<=x[35:24]<=y[35:24]?x:y; hi<=x[35:24]<=y[35:24]?y:x;
        end
        assign middle[h]=lo;assign middle[h+2]=hi;
    end
    for(genvar h=0;h<2;h=h+1) begin : stride_one
        wire [35:0] x=middle[2*h],y=middle[2*h+1];
        reg [35:0] lo,hi;
        always @(posedge clk) begin
            lo<=x[35:24]<=y[35:24]?x:y; hi<=x[35:24]<=y[35:24]?y:x;
        end
        assign winners[72*h+:72]={hi,lo};
    end
endmodule

module neon_top4_component #(parameter WEAK=6)(
    input wire clk,rst,in_valid,input wire [1023:0] llr,input wire [7:0] tie_start,
    input wire [1:0] iteration,output reg out_valid,output reg [255:0] hard,output reg [1023:0] ext
);
    `include "rtl/bch256_math.svh"
    `include "rtl/bch256_softvote.svh"
    localparam N=1<<WEAK, ORDER=4*WEAK, REDUCE=3*WEAK;
    localparam [35:0] EMPTY={12'hfff,24'd0};
    wire [255:0] signs;
    for(genvar i=0;i<256;i=i+1) assign signs[i]=llr[4*i+3];
    wire [16:0] syn,ordered_syn;
    for(genvar j=0;j<17;j=j+1) begin : syndrome
        localparam [255:0] MASK=neon_check_mask(j);
        assign syn[j]=^(signs&MASK);
    end
    wire [13*WEAK-1:0] weak_in,weak_scored;
    wire [1023:0] ordered_llr,score_llr;
    wire [1:0] ordered_iter,score_iter;
    wire ordered_valid;
    neon_weak_tournament #(.COUNT(WEAK)) weak_order(clk,llr,tie_start,weak_in);
    neon_vector_delay #(.WIDTH(1043),.DEPTH(ORDER)) align_order(clk,{llr,syn,iteration},{ordered_llr,ordered_syn,ordered_iter});
    reg [ORDER-1:0] valid_order;
    always @(posedge clk) if(rst) valid_order<=0;else valid_order<={valid_order[ORDER-2:0],in_valid};
    assign ordered_valid=valid_order[ORDER-1];
    neon_vector_delay #(.WIDTH(1026+13*WEAK),.DEPTH(5)) align_locator(
        clk,{ordered_llr,ordered_iter,weak_in},{score_llr,score_iter,weak_scored});
    wire [16:0] tags[0:255],weak_tag[0:WEAK-1];
    for(genvar i=0;i<256;i=i+1) assign tags[i]=neon_tag(i);
    for(genvar j=0;j<WEAK;j=j+1) assign weak_tag[j]=tags[weak_in[13*j+:8]];
    wire [1:0] kind[0:N-1];wire [15:0] roots[0:N-1];wire [N/2-1:0] pair_valid;
    for(genvar p=0;p<N/2;p=p+1) begin : pair_lane
        wire [16:0] base[0:WEAK-1];assign base[0]=ordered_syn;
        for(genvar j=1;j<WEAK;j=j+1) assign base[j]=base[j-1]^(((p>>(j-1))&1)?weak_tag[j]:17'd0);
        neon_bch256_chase_pair locator(clk,rst,ordered_valid,base[WEAK-1][16],base[WEAK-1][15:0],
            weak_tag[0][15:0],pair_valid[p],kind[2*p],kind[2*p+1],roots[2*p],roots[2*p+1]);
    end
    wire [767:0] table_in;
    for(genvar i=0;i<256;i=i+1) begin : lookup_entry
        wire [3:0] v=score_llr[4*i+:4];
        wire [2:0] mag=v[3]?-v:v;
        wire [WEAK-1:0] hits;
        for(genvar j=0;j<WEAK;j=j+1) assign hits[j]=weak_scored[13*j+:8]==i;
        assign table_in[3*i+:3]={|hits,mag[2:1]};
    end
    function automatic [2:0] weight(input [1:0] q);
        case(q) 0:weight=0;1:weight=2;2:weight=5;default:weight=7;endcase
    endfunction
    function automatic [5:0] clear_highest(input [5:0] bits);
        reg found;
        begin clear_highest=bits;found=0;
            for(integer j=5;j>=0;j=j-1) if(bits[j] && !found) begin clear_highest[j]=0;found=1;end
        end
    endfunction
    wire [143:0] tree[1:2*N-1];
    // The canonical test mask equals the final subset of weak positions. Reject
    // root hits on a weak position: that word is emitted by its canonical mask.
    // Removing its highest 2-outside_count weak flips gives its earliest source test.
    for(genvar c=0;c<N;c=c+1) begin : candidate
        localparam [5:0] MASK=c,PRIOR1=clear_highest(MASK),PRIOR0=clear_highest(PRIOR1);
        wire [5:0] partial[0:WEAK];assign partial[0]=0;
        for(genvar j=0;j<WEAK;j=j+1)
            assign partial[j+1]=partial[j]+(((c>>j)&1)?weak_scored[13*j+9+:3]:3'd0);
        reg [2:0] la,lb;
        reg [1:0] k;reg [15:0] pos;reg [5:0] weak_sum;
        always @(posedge clk) begin
            la<=table_in[3*roots[c][15:8]+:3];lb<=table_in[3*roots[c][7:0]+:3];
            k<=kind[c];pos<=roots[c];weak_sum<=partial[WEAK];
        end
        wire legal=k!=0 && !(k>=2 && la[2]) && !(k==3 && lb[2]);
        wire [5:0] metric=weak_sum+(k>=2?weight(la[1:0]):3'd0)+(k==3?weight(lb[1:0]):3'd0);
        wire [5:0] priority_key=k==1?PRIOR0:k==2?PRIOR1:MASK;
        reg [35:0] leaf;
        always @(posedge clk) leaf<=legal?{metric,priority_key,MASK,k,pos}:EMPTY;
        assign tree[N+c]={EMPTY,EMPTY,EMPTY,leaf};
    end
    for(genvar node=1;node<N;node=node+1) begin : shortlist
        neon_top4_merge merge(clk,tree[2*node],tree[2*node+1],tree[node]);
    end
    wire [1023:0] final_llr;wire [1:0] final_iter;wire [13*WEAK-1:0] final_weak;
    neon_vector_delay #(.WIDTH(1026+13*WEAK),.DEPTH(2+REDUCE)) align_winners(
        clk,{score_llr,score_iter,weak_scored},{final_llr,final_iter,final_weak});
    reg [REDUCE+1:0] valid_pipe;
    always @(posedge clk) begin
        if(rst) begin valid_pipe<=0;out_valid<=0;end
        else begin valid_pipe<={valid_pipe[REDUCE:0],pair_valid[0]};out_valid<=valid_pipe[REDUCE+1];end
    end
    wire [5:0] cost[0:3];wire [255:0] diff[0:3];
    for(genvar k=0;k<4;k=k+1) begin : expand_only_four
        wire [35:0] d=tree[1][36*k+:36];
        assign cost[k]=d[35:30];
        for(genvar i=0;i<256;i=i+1) begin : position
            wire [WEAK-1:0] subset;
            for(genvar j=0;j<WEAK;j=j+1) assign subset[j]=d[18+j] && final_weak[13*j+:8]==i;
            assign diff[k][i]=(|subset) || (d[17:16]>=2 && d[15:8]==i) || (d[17:16]==3 && d[7:0]==i);
        end
    end
    for(genvar i=0;i<256;i=i+1) begin : decision
        wire [3:0] v=final_llr[4*i+:4];
        wire sign=v[3]^(cost[0]!=63 && diff[0][i]);
        wire [5:0] rival=(diff[1][i]!=diff[0][i] && cost[1]!=63)?cost[1]:
                         (diff[2][i]!=diff[0][i] && cost[2]!=63)?cost[2]:
                         (diff[3][i]!=diff[0][i] && cost[3]!=63)?cost[3]:6'd63;
        always @(posedge clk) begin hard[i]<=sign;ext[4*i+:4]<=neon_bounded_vote(rival,cost[0],sign,v,final_iter);end
    end
endmodule

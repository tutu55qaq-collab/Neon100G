// Sort short descriptors once. Each coordinate then selects the first opposite
// decision in that order, sharing the metric comparisons across all 256 bits.
module neon_ranked_rivals #(parameter WEAK=6, N=1<<WEAK, WIDTH=24+WEAK)(
    input wire clk, input wire [N*WIDTH-1:0] descriptors,
    input wire [WEAK*8-1:0] weak_positions,
    output wire [5:0] best, output wire [255:0] flips, output wire [1535:0] rivals
);
    localparam SORT_STAGES=WEAK*(WEAK+1)/2;
    localparam PRIORITY_STAGES=(WEAK+1)/2;
    wire [N*WIDTH-1:0] order[0:SORT_STAGES];
    assign order[0]=descriptors;
    for(genvar level=0;level<WEAK;level=level+1) begin : sort_level
        for(genvar pass=0;pass<=level;pass=pass+1) begin : sort_pass
            localparam STAGE=level*(level+1)/2+pass, STRIDE=1<<(level-pass);
            for(genvar lane=0;lane<N;lane=lane+1) if((lane&STRIDE)==0) begin : compare
                localparam OTHER=lane|STRIDE;
                wire [WIDTH-1:0] a=order[STAGE][lane*WIDTH+:WIDTH], b=order[STAGE][OTHER*WIDTH+:WIDTH];
                // Cost followed by the original subset index is a unique stable key.
                wire swap=((lane>>(level+1))&1) ? a[WIDTH-1:18]<b[WIDTH-1:18] : a[WIDTH-1:18]>b[WIDTH-1:18];
                reg [WIDTH-1:0] lo,hi;
                always @(posedge clk) begin lo<=swap?b:a;hi<=swap?a:b;end
                assign order[STAGE+1][lane*WIDTH+:WIDTH]=lo;
                assign order[STAGE+1][OTHER*WIDTH+:WIDTH]=hi;
            end
        end
    end
    wire [WEAK*8-1:0] sorted_weak,output_weak;
    neon_vector_delay #(.WIDTH(8*WEAK),.DEPTH(SORT_STAGES)) wp_sort(clk,weak_positions,sorted_weak);
    neon_vector_delay #(.WIDTH(8*WEAK),.DEPTH(PRIORITY_STAGES)) wp_out(clk,sorted_weak,output_weak);
    wire [WIDTH-1:0] sorted[0:N-1];
    for(genvar c=0;c<N;c=c+1) assign sorted[c]=order[SORT_STAGES][WIDTH*c+:WIDTH];
    neon_vector_delay #(.WIDTH(6),.DEPTH(PRIORITY_STAGES)) cost_out(clk,sorted[0][WIDTH-1-:6],best);
    wire [255+WEAK:0] winner;
    wire [(256+WEAK)*6-1:0] alternative;
    // Ordinary positions need only the locator roots. Six extra lanes compute
    // the subset contribution at the weak positions, which are shared by all candidates.
    for(genvar pos=0;pos<256+WEAK;pos=pos+1) begin : coordinate
        wire [7:0] address;
        if(pos<256) assign address=pos;
        else assign address=sorted_weak[(pos-256)*8+:8];
        wire [N-1:0] toggled;
        wire [N-1:0] hit[0:PRIORITY_STAGES];
        wire [N*6-1:0] cost[0:PRIORITY_STAGES];
        for(genvar c=0;c<N;c=c+1) begin : candidate
            wire [1:0] kind=sorted[c][17:16];
            wire roots=(kind>=2 && sorted[c][15:8]==address) ^ (kind==3 && sorted[c][7:0]==address);
            if(pos<256) assign toggled[c]=roots;
            else assign toggled[c]=roots^sorted[c][18+pos-256];
            assign hit[0][c]=(toggled[c]^toggled[0]);
            assign cost[0][6*c+:6]=sorted[c][WIDTH-1-:6];
        end
        for(genvar s=0;s<PRIORITY_STAGES;s=s+1) begin : choose
            localparam INPUTS=N>>(2*s), RADIX=INPUTS==2?2:4;
            for(genvar j=0;j<INPUTS/RADIX;j=j+1) begin : group
                localparam BASE=RADIX*j;
                reg exists;reg [5:0] metric;
                always @(posedge clk) exists<=|hit[s][BASE+:RADIX];
                if(RADIX==2) begin
                    always @(posedge clk) metric<=hit[s][BASE]?cost[s][6*BASE+:6]:cost[s][6*(BASE+1)+:6];
                end else begin
                    always @(posedge clk) metric<=hit[s][BASE]?cost[s][6*BASE+:6]:
                        hit[s][BASE+1]?cost[s][6*(BASE+1)+:6]:
                        hit[s][BASE+2]?cost[s][6*(BASE+2)+:6]:cost[s][6*(BASE+3)+:6];
                end
                assign hit[s+1][j]=exists;assign cost[s+1][6*j+:6]=metric;
            end
        end
        neon_vector_delay #(.WIDTH(1),.DEPTH(PRIORITY_STAGES)) win_out(clk,toggled[0],winner[pos]);
        assign alternative[pos*6+:6]=hit[PRIORITY_STAGES][0]?cost[PRIORITY_STAGES][5:0]:6'd63;
    end
    for(genvar pos=0;pos<256;pos=pos+1) begin : scatter
        wire [WEAK-1:0] select_weak;
        wire [6:0] combined[0:WEAK];
        assign combined[0]=0;
        for(genvar j=0;j<WEAK;j=j+1) begin : pick
            assign select_weak[j]=output_weak[j*8+:8]==pos;
            assign combined[j+1]=combined[j] | (select_weak[j]?{winner[256+j],alternative[6*(256+j)+:6]}:7'd0);
        end
        assign {flips[pos],rivals[6*pos+:6]}=(|select_weak)?combined[WEAK]:{winner[pos],alternative[6*pos+:6]};
    end
endmodule

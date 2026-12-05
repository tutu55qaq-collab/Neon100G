// Time-multiplexed bit-exact soft component, two candidates per issue clock.
// The first minimum in numeric mask order wins all ties, as in the encoder-independent model.
module neon_chase_component(
    input wire clk,rst,start, input wire [1023:0] llr,
    input wire [7:0] tie_start, input wire [1:0] iteration, input wire tapered,
    output wire ready, output reg done, output reg [255:0] hard, output reg [1023:0] ext
);
    `include "rtl/bch256_math.svh"
    localparam IDLE=0, SELECT_WEAK=1, ISSUE=2, DRAIN=3, FINISH=4;
    reg [2:0] state;
    assign ready=state==IDLE;
    function automatic [2:0] magnitude(input [3:0] v);
        magnitude=v[3] ? -v : v;
    endfunction
    wire [255:0] sign_in;
    for(genvar p=0;p<256;p=p+1) assign sign_in[p]=llr[4*p+3];
    wire [16:0] input_syn;
    for(genvar k=0;k<17;k=k+1) begin : syndrome_bits
        localparam [255:0] MASK=neon_check_mask(k);
        assign input_syn[k]=^(sign_in&MASK);
    end
    wire [16:0] tag[0:255];
    for(genvar p=0;p<256;p=p+1) assign tag[p]=neon_tag(p);

    reg [1023:0] saved;
    reg [255:0] base_sign,remaining,buckets[0:7],after_start;
    reg [16:0] word_s;
    reg [7:0] weak_pos[0:5];
    reg [15:0] weak_tag[0:5];
    reg [2:0] weak_mag[0:5],selected,width;
    reg [1:0] round_number;
    reg [5:0] pair_no,last_pair;
    reg [255:0] eligible,selected_bucket;
    reg [7:0] next_pos;
    always @* begin
        selected_bucket=0;
        for(integer m=7;m>=0;m=m-1)
            if(|(buckets[m]&remaining)) selected_bucket=buckets[m]&remaining;
        eligible=|(selected_bucket&after_start) ? selected_bucket&after_start : selected_bucket;
        next_pos=0;
        for(integer pos=255;pos>=0;pos=pos-1) if(eligible[pos]) next_pos=pos;
    end
    reg [15:0] base_s;
    always @* begin
        base_s=word_s[15:0];
        for(integer j=1;j<6;j=j+1) if(pair_no[j-1]) base_s=base_s^weak_tag[j];
    end
    wire pair_done;
    wire [1:0] kind[0:1]; wire [15:0] roots[0:1];
    neon_bch256_chase_pair locator(clk,rst,state==ISSUE,word_s[16]^(^pair_no),
        base_s,weak_tag[0],pair_done,kind[0],kind[1],roots[0],roots[1]);
    reg [5:0] pairs[0:4];
    reg [255:0] flips[0:1];
    reg [5:0] cost[0:1];
    for(genvar lane=0;lane<2;lane=lane+1) begin : score
        wire [5:0] subset={pairs[4][4:0],lane[0]};
        wire [7:0] a=roots[lane][15:8], b=roots[lane][7:0];
        reg [255:0] v;
        integer total;
        always @* begin
            v=0; total=0;
            for(integer j=0;j<6;j=j+1) if(subset[j]) begin
                v[weak_pos[j]]=1; total=total+weak_mag[j];
            end
            if(kind[lane]>=2) begin
                if(v[a]) total=total-magnitude(saved[4*a+:4]);
                else total=total+magnitude(saved[4*a+:4]);
                v[a]=!v[a];
            end
            if(kind[lane]==3) begin
                if(v[b]) total=total-magnitude(saved[4*b+:4]);
                else total=total+magnitude(saved[4*b+:4]);
                v[b]=!v[b];
            end
            flips[lane]=v; cost[lane]=kind[lane]==0 ? 6'd63 : total[5:0];
        end
    end
    reg [5:0] best, min_flip[0:255],min_keep[0:255];
    reg [255:0] winner;
    function automatic [5:0] min3(input [5:0] a,b,c);
        reg [5:0] least;
        begin least=a<b?a:b; min3=least<c?least:c; end
    endfunction
    function automatic [3:0] feedback(input [5:0] rival,winning,input neg,
                                       input signed [3:0] channel,input [1:0] iter);
        integer vote;
        begin
            if(winning==63) vote=0;
            else if(rival==63) vote=(neg?-1:1)*(int'(iter)+1);
            else begin
                vote=(neg?-1:1)*(int'(rival)-int'(winning))-$signed(channel);
                vote=(vote+(vote>0?1:-1))/2;
            end
            feedback=(vote>7)?4'h7:(vote< -7)?4'h9:vote[3:0];
        end
    endfunction
    always @(posedge clk) begin
        done<=0;
        pairs[0]<=pair_no;
        for(integer k=1;k<5;k=k+1) pairs[k]<=pairs[k-1];
        if(rst) state<=IDLE;
        else case(state)
            IDLE: if(start) begin
                saved<=llr; base_sign<=sign_in; word_s<=input_syn;
                round_number<=iteration; selected<=0; remaining<={256{1'b1}};
                width<=tapered && iteration>=2 ? (iteration==2?5:3) : 6;
                last_pair<=tapered && iteration>=2 ? (iteration==2?15:3) : 31;
                for(integer i=0;i<256;i=i+1) begin
                    after_start[i]<=i>=tie_start;
                    for(integer m=0;m<8;m=m+1) buckets[m][i]<=magnitude(llr[4*i+:4])==m;
                    min_flip[i]<=63; min_keep[i]<=63;
                end
                best<=63; winner<=0; state<=SELECT_WEAK;
            end
            SELECT_WEAK: begin
                weak_pos[selected]<=next_pos; weak_tag[selected]<=tag[next_pos][15:0];
                weak_mag[selected]<=magnitude(saved[4*next_pos+:4]);
                remaining[next_pos]<=0; selected<=selected+1;
                if(selected+1==width) begin state<=ISSUE; pair_no<=0; end
            end
            ISSUE: if(pair_no==last_pair) state<=DRAIN; else pair_no<=pair_no+1;
            FINISH: begin
                hard<=base_sign^winner;
                for(integer i=0;i<256;i=i+1)
                    ext[4*i+:4]<=feedback(winner[i]?min_keep[i]:min_flip[i],best,
                                          base_sign[i]^winner[i],saved[4*i+:4],round_number);
                done<=1; state<=IDLE;
            end
            default: ;
        endcase
        if(!rst && pair_done) begin
            for(integer i=0;i<256;i=i+1) begin
                min_flip[i]<=min3(min_flip[i],flips[0][i]?cost[0]:6'd63,flips[1][i]?cost[1]:6'd63);
                min_keep[i]<=min3(min_keep[i],flips[0][i]?6'd63:cost[0],flips[1][i]?6'd63:cost[1]);
            end
            if(cost[0]<best && cost[0]<=cost[1]) begin best<=cost[0]; winner<=flips[0]; end
            else if(cost[1]<best) begin best<=cost[1]; winner<=flips[1]; end
            if(pairs[4]==last_pair) state<=FINISH;
        end
    end
endmodule

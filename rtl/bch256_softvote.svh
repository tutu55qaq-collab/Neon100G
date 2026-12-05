// With symmetric 4-bit LLR the finite decision saturates for any metric gap >= 20.
function automatic [3:0] neon_bounded_vote(input [5:0] rival,best,input neg,
                                           input signed [3:0] channel,input [1:0] iteration);
    reg [5:0] gap;
    reg [3:0] fallback;
    reg signed [5:0] delta,v,biased;
    begin
        gap=rival-best;
        fallback={2'd0,iteration}+4'd1;
        delta=$signed({1'b0,gap[4:0]});
        v=(neg?-delta:delta)-$signed({{2{channel[3]}},channel});
        // For negative values arithmetic shift rounds the desired half away from zero.
        biased=v+(v>0?6'sd1:6'sd0);
        if(best==63) neon_bounded_vote=0;
        else if(rival==63) neon_bounded_vote=neg?-fallback:fallback;
        else if(gap>=20) neon_bounded_vote=neg?4'h9:4'h7;
        else if(v>=13) neon_bounded_vote=4'h7;
        else if(v<= -13) neon_bounded_vote=4'h9;
        else neon_bounded_vote=biased[4:1];
    end
endfunction

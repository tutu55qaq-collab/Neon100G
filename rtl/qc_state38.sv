// A normalized check has either two unequal minima and one exceptional edge,
// or equal minima for which the index has no effect on any outgoing message.
module neon_qc_state_pack(input wire [39:0] state,output wire [37:0] packed_state);
    function automatic [319:0] rank_table;
        integer a,b;
        begin
            rank_table=0;
            for(b=0;b<8;b=b+1) for(a=0;a<=b;a=a+1)
                rank_table[5*(8*b+a)+:5]=(a==b)?28:b*(b-1)/2+a;
        end
    endfunction
    localparam [319:0] RANKS=rank_table();
    wire [4:0] rank=RANKS[5*state[5:0]+:5];
    assign packed_state={state[38:11],rank,rank==28?{2'b00,state[2:0]}:state[10:6]};
endmodule

module neon_qc_state_unpack(input wire [37:0] packed_state,input wire degree29,output wire [39:0] state);
    function automatic [191:0] minimum_table;
        integer a,b,r;
        begin
            minimum_table=0;
            for(b=1;b<8;b=b+1) for(a=0;a<b;a=a+1) begin
                r=b*(b-1)/2+a;
                minimum_table[6*r+:6]={b[2:0],a[2:0]};
            end
        end
    endfunction
    localparam [191:0] MINIMA=minimum_table();
    wire [4:0] rank=packed_state[9:5];
    wire equal_minima=rank==28;
    wire [5:0] pair=equal_minima?{2{packed_state[2:0]}}:MINIMA[6*rank+:6];
    wire [27:0] signs=packed_state[37:10];
    // For an odd check degree the XOR of all extrinsic signs is zero.
    assign state={degree29 && (^signs),signs,equal_minima?5'd31:packed_state[4:0],pair};
endmodule

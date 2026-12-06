// A new tag can enter only one of the three slots in each visit. A live
// tag returns after exactly GROUPS visits, so at most one slot can be on
// pass six. Only that slot uses the outer syndrome for early stopping.
module neon_qc267_stream_bch #(parameter SNAP=738,GROUPS=12)(
    input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [1007:0] history,input wire [3068:0] scan_hard,
    output wire [2:0] outer_zero,scan_valid,output wire [47:0] scan_tags,output wire [5:0] scan_group);
    wire [62:0] owner,following;wire [6:0] position,next_position;
    neon_qc267_layer_control #(.OFFSET(SNAP)) cohort(phase,visit_index,history,owner,following,position,next_position);
    wire [3:0] batch=visit_index-SNAP/84-(phase<SNAP%84);
    wire [3:0] due=visit_index-(GROUPS-1);
    wire scanning=!rst && position>=1 && position<=57;
    assign scan_tags=owner[6+:48];
    assign scan_group=scanning ? position-1'b1 : 0;
    assign scan_valid=owner[2:0] & {3{scanning}};
    wire [2:0] sixth;
    for(genvar j=0;j<3;j=j+1) assign sixth[j]=owner[j] && owner[54+3*j+:3]==6;
    wire [1022:0] hard=sixth[0] ? scan_hard[0+:1023] :
                       sixth[1] ? scan_hard[1023+:1023] : scan_hard[2046+:1023];
    wire valid,last,bad;
    neon_qc_outer_probe probe(clk,rst,scanning && (|sixth),scan_group==56,hard,valid,last,bad);
    reg [2:0] result[0:15];
    reg any_bad;
    always @(posedge clk) begin
        if(rst || position==1) any_bad<=0;
        else if(valid) any_bad<=any_bad || bad;
        if(!rst && position==1) result[batch]<=0;
        if(valid && last) result[batch]<=sixth & {3{!(any_bad || bad)}};
    end
    assign outer_zero=result[due];
endmodule

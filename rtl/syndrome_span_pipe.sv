// One registered elimination stage per possible pivot. A stage captures the first
// independent residual which reaches it while building a basis; later inputs see that pivot.
module neon_syndrome_span_pipe #(parameter LOCAL_VERIFY=0)(
    input wire clk,rst,start,in_valid,input wire [16:0] row_s,col_s,
    output wire ready,output reg done,accepted,
    input wire [7:0] patch_row,output wire [7:0] patch_mask,output wire [63:0] coordinates
);
    `include "rtl/bch256_math.svh"
    localparam IDLE=0,LOAD=1,WAIT_LOAD=2,FIND=3,WAIT_FIND=4,PREP=5,BUILD=6,WAIT_BUILD=7,
               CHECK_BASIS=8,SOLVE=9,WAIT_SOLVE=10,VERIFY=11,FINISH=12,DRAIN_VERIFY=13;
    reg [3:0] state,num;
    reg [7:0] pos,coord[0:7];
    reg bad;
    reg [16:0] support[0:7],delta[0:7];
    (* ram_style="distributed" *) reg [16:0] rows[0:255],cols[0:255];
    (* ram_style="distributed" *) reg [7:0] patch[0:255];
    wire [16:0] tags[0:255];
    for(genvar p=0;p<256;p=p+1) assign tags[p]=neon_tag(p);
    assign ready=state==LOAD;assign patch_mask=accepted?patch[patch_row]:8'd0;
    // Operation 0 builds the received syndrome basis, 1 finds physical coordinates,
    // 2 builds a tagged coordinate basis, and 3 solves row patches.
    wire [2:0] control[0:8];wire [7:0] index_in[0:8],mix[0:8];wire [16:0] v[0:8];
    wire issue=(state==LOAD && in_valid) || state==FIND || state==BUILD || state==SOLVE;
    assign control[0]={issue,(state==BUILD || state==SOLVE),(state==FIND || state==SOLVE)};
    assign index_in[0]=pos;
    assign v[0]=state==LOAD?row_s:state==FIND?tags[pos]:state==BUILD?support[pos[2:0]]:rows[pos];
    assign mix[0]=state==BUILD?(8'd1<<pos[2:0]):8'd0;
    wire [7:0] used;
    wire clear_basis=(state==IDLE && start) || state==PREP;
    for(genvar k=0;k<8;k=k+1) begin : eliminate
        reg [16:0] basis,pivot;reg [7:0] coefficient;reg occupied;
        reg [16:0] value_q;reg [7:0] mix_q,index_q;reg [2:0] control_q;
        wire insert=control[k][2] && !control[k][0] && !occupied && v[k]!=0;
        wire use_pivot=occupied && (|(v[k]&pivot));
        always @(posedge clk) begin
            if(rst || clear_basis) occupied<=0;
            else if(insert) begin
                occupied<=1;basis<=v[k];pivot<=v[k]&(-v[k]);coefficient<=mix[k];
            end
            value_q<=insert?17'd0:(v[k]^(use_pivot?basis:17'd0));
            mix_q<=insert?8'd0:(mix[k]^(use_pivot?coefficient:8'd0));
            index_q<=index_in[k];control_q<=rst?3'd0:control[k];
        end
        assign used[k]=occupied;assign coordinates[8*k+:8]=coord[k];
        assign v[k+1]=value_q;assign mix[k+1]=mix_q;assign index_in[k+1]=index_q;assign control[k+1]=control_q;
    end
    // Occupied stages form a contiguous prefix. Comparing its mask needs no popcount.
    reg [7:0] active_coords;
    wire [7:0] expected_used=LOCAL_VERIFY?active_coords:(9'd1<<num)-1;
    reg [16:0] expected_column;
    always @* begin
        expected_column=0;
        for(integer j=0;j<8;j=j+1) if(j<num && pos==coord[j]) expected_column=expected_column^delta[j];
    end
    wire verification_done,verification_bad;
    if(LOCAL_VERIFY) begin : local_columns
        reg [16:0] term[0:7],expected_q,observed,observed_q;
        reg [1:0] valid_pipe,last_pipe;
        reg sticky;
        for(genvar j=0;j<8;j=j+1) begin : column
            always @(posedge clk) term[j]<=active_coords[j] && pos==coord[j]?delta[j]:17'd0;
        end
        // The physical coordinate search visits each column once, so at most one term is active.
        always @(posedge clk) begin
            expected_q<=term[0]|term[1]|term[2]|term[3]|term[4]|term[5]|term[6]|term[7];
            observed<=cols[pos];observed_q<=observed;
            if(rst || (state==IDLE && start)) begin valid_pipe<=0;last_pipe<=0;sticky<=0;end
            else begin
                valid_pipe<={valid_pipe[0],state==VERIFY};
                last_pipe<={last_pipe[0],state==VERIFY && pos==255};
                if(valid_pipe[1] && observed_q!=expected_q) sticky<=1;
            end
        end
        assign verification_done=last_pipe[1];assign verification_bad=sticky;
    end else begin assign verification_done=0;assign verification_bad=0;end
    always @(posedge clk) begin
        done<=0;
        if(rst) begin state<=IDLE;accepted<=0;end
        else begin
            case(state)
                IDLE: if(start) begin
                    state<=LOAD;pos<=0;num<=0;bad<=0;accepted<=0;active_coords<=0;
                    for(integer j=0;j<8;j=j+1) begin coord[j]<=0;support[j]<=0;delta[j]<=0;end
                end
                LOAD: if(in_valid) begin
                    rows[pos]<=row_s;cols[pos]<=col_s;
                    pos<=pos+1;if(pos==255) state<=WAIT_LOAD;
                end
                FIND: begin pos<=pos+1;if(pos==255) state<=WAIT_FIND;end
                PREP: begin
                    if(bad || !num || used!=expected_used) begin bad<=1;state<=FINISH;end
                    else begin pos<=0;state<=BUILD;end
                end
                BUILD: begin
                    if(pos+1==num) begin pos<=0;state<=WAIT_BUILD;end else pos<=pos+1;
                end
                CHECK_BASIS: begin
                    if(bad || used!=expected_used) begin bad<=1;state<=FINISH;end else state<=SOLVE;
                end
                SOLVE: begin pos<=pos+1;if(pos==255) state<=WAIT_SOLVE;end
                VERIFY: begin
                    if(!LOCAL_VERIFY && cols[pos]!=expected_column) bad<=1;
                    pos<=pos+1;if(pos==255) state<=LOCAL_VERIFY?DRAIN_VERIFY:FINISH;
                end
                DRAIN_VERIFY: if(verification_done) state<=FINISH;
                FINISH: begin accepted<=!bad && !verification_bad;done<=1;state<=IDLE;end
                default: ;
            endcase
            if(control[8][2]) case(control[8][1:0])
                0: begin
                    if(v[8]!=0) bad<=1;
                    if(index_in[8]==255) begin pos<=0;state<=FIND;end
                end
                1: begin
                    if(v[8]==0) begin
                        if(num==8) bad<=1;
                        else begin
                            coord[num]<=index_in[8];support[num]<=tags[index_in[8]];num<=num+1;
                            active_coords<={active_coords[6:0],1'b1};
                        end
                    end
                    if(index_in[8]==255) state<=PREP;
                end
                2: begin
                    if(v[8]!=0) bad<=1;
                    if(index_in[8]+1==num) state<=CHECK_BASIS;
                end
                3: begin
                    if(v[8]!=0) bad<=1;
                    patch[index_in[8]]<=mix[8];
                    for(integer j=0;j<8;j=j+1) if(mix[8][j]) delta[j]<=delta[j]^tags[index_in[8]];
                    if(index_in[8]==255) begin pos<=0;state<=VERIFY;end
                end
            endcase
        end
    end
endmodule

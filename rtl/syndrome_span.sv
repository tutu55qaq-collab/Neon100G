// Find up to eight suspect physical coordinates from the row syndrome subspace.
// Each returned patch is provisional until all perpendicular syndromes also agree.
module neon_syndrome_span(
    input wire clk,rst,start,in_valid,input wire [16:0] row_s,col_s,
    output wire ready,output reg done,accepted,
    input wire [7:0] patch_row,output wire [7:0] patch_mask,output wire [63:0] coordinates
);
    `include "rtl/bch256_math.svh"
    localparam IDLE=0,LOAD=1,FIND=2,PREP=3,BASIS=4,SOLVE=5,VERIFY=6,FINISH=7;
    reg [2:0] state;reg [3:0] rank_q,num;
    reg [7:0] pos;
    reg bad;
    reg [16:0] basis[0:7],pivot[0:7],support_tag[0:7],delta[0:7];
    reg [7:0] coord[0:7],coeff[0:7];
    wire [16:0] tags[0:255];
    for(genvar i=0;i<256;i=i+1) assign tags[i]=neon_tag(i);
    (* ram_style="distributed" *) reg [16:0] stored_rows[0:255],stored_cols[0:255];
    (* ram_style="distributed" *) reg [7:0] patches[0:255];
    wire [16:0] fold[0:8];wire [7:0] combination[0:8];
    assign fold[0]=state==LOAD?row_s:state==BASIS?support_tag[pos[2:0]]:state==SOLVE?stored_rows[pos]:tags[pos];
    assign combination[0]=state==BASIS?(8'd1<<pos[2:0]):8'd0;
    for(genvar i=0;i<8;i=i+1) begin : basis_step
        wire use_vector=|(fold[i]&pivot[i]);
        assign fold[i+1]=fold[i]^(use_vector?basis[i]:17'd0);
        assign combination[i+1]=combination[i]^(use_vector?coeff[i]:8'd0);
        assign coordinates[8*i+:8]=coord[i];
    end
    assign ready=state==LOAD;
    assign patch_mask=accepted?patches[patch_row]:8'd0;
    reg [16:0] expected_column;
    always @* begin
        expected_column=0;
        for(integer j=0;j<8;j=j+1) if(j<num && pos==coord[j]) expected_column=expected_column^delta[j];
    end
    always @(posedge clk) begin
        done<=0;
        if(rst) begin state<=IDLE;accepted<=0; end
        else case(state)
            IDLE: if(start) begin
                state<=LOAD;pos<=0;rank_q<=0;num<=0;bad<=0;accepted<=0;
                for(integer j=0;j<8;j=j+1) begin
                    pivot[j]<=0;basis[j]<=0;delta[j]<=0;coord[j]<=0;support_tag[j]<=0;coeff[j]<=0;
                end
            end
            LOAD: if(in_valid) begin
                stored_rows[pos]<=row_s;stored_cols[pos]<=col_s;
                if(fold[8]!=0) begin
                    if(rank_q==8) bad<=1;
                    else begin
                        basis[rank_q]<=fold[8];pivot[rank_q]<=fold[8]&(-fold[8]);
                        rank_q<=rank_q+1;
                    end
                end
                pos<=pos+1;if(pos==255) state<=FIND;
            end
            FIND: begin
                if(fold[8]==0) begin
                    if(num==8) bad<=1;
                    else begin coord[num]<=pos;support_tag[num]<=tags[pos];num<=num+1;end
                end
                pos<=pos+1;if(pos==255) state<=PREP;
            end
            PREP: begin
                if(rank_q==0 || rank_q!=num || bad) begin bad<=1;state<=FINISH;end
                else begin
                    for(integer j=0;j<8;j=j+1) begin basis[j]<=0;pivot[j]<=0;coeff[j]<=0;end
                    state<=BASIS;
                end
            end
            BASIS: begin
                if(fold[8]==0) begin bad<=1;state<=FINISH;end
                else begin
                    basis[pos[2:0]]<=fold[8];pivot[pos[2:0]]<=fold[8]&(-fold[8]);coeff[pos[2:0]]<=combination[8];
                    if(pos+1==num) begin pos<=0;state<=SOLVE;end else pos<=pos+1;
                end
            end
            SOLVE: begin
                if(fold[8]!=0) bad<=1;
                patches[pos]<=combination[8];
                for(integer j=0;j<8;j=j+1) if(combination[8][j]) delta[j]<=delta[j]^tags[pos];
                pos<=pos+1;if(pos==255) state<=VERIFY;
            end
            VERIFY: begin
                if(stored_cols[pos]!=expected_column) bad<=1;
                pos<=pos+1;if(pos==255) state<=FINISH;
            end
            FINISH: begin accepted<=!bad;done<=1;state<=IDLE;end
        endcase
    end
endmodule

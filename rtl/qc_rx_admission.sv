// Count complete codewords from the accepted raw receive stream. The
// Group-delay feedback supplies the original owner and validity;
// the two syndrome flags are sampled only at that owner's decision edge.
module neon_qc_rx_admission #(parameter MAX_STARTS=3,GROUPS=14)(
    input wire clk,rst,force_six,in_valid,in_ready,input wire [4:0] in_chunks,
    input wire [2:0] inner_zero,outer_zero,output wire [1:0] grants,
    output wire [2:0] active,first,retired,output wire [47:0] tags,retired_tags,
    output wire [8:0] passes,retired_passes,output wire error
);
    reg [11:0] partial_word;
    reg [4:0] waiting_words;
    wire [12:0] after_input={1'b0,partial_word}+(in_valid && in_ready ? in_chunks : 5'd0);
    wire [5:0] complete={1'b0,waiting_words}+after_input[12];
    wire [1:0] available=complete>=3 ? 2'd3 : complete[1:0];
    wire visit,late,invalid;wire [3:0] group_number;
    reg [6:0] phase;
    reg [3:0] past_group[0:GROUPS-1];reg [47:0] past_tags[0:GROUPS-1];reg [2:0] past_active[0:GROUPS-1];
    wire [2:0] finished=phase==79 ? past_active[GROUPS-1] : 3'd0;
    neon_qc_cyclic_admission #(.MAX_STARTS(MAX_STARTS),.GROUPS(GROUPS)) control(clk,rst,1'b1,force_six,available,
        past_group[GROUPS-1],finished,inner_zero,outer_zero,past_tags[GROUPS-1],visit,grants,active,first,tags,passes,
        group_number,retired,retired_tags,retired_passes,late,invalid);
    reg count_error;
    assign error=late || invalid || count_error;
    always @(posedge clk) begin
        if(rst) begin
            partial_word<=0;waiting_words<=0;phase<=0;count_error<=0;
            for(integer k=0;k<GROUPS;k=k+1) past_active[k]<=0;
        end else begin
            partial_word<=after_input[11:0];waiting_words<=complete-grants;
            if(complete-grants>31 || visit!=(phase==0)) count_error<=1;
            phase<=phase==83 ? 0 : phase+1'b1;
            if(visit) begin
                past_active[0]<=active;past_tags[0]<=tags;past_group[0]<=group_number;
                for(integer k=1;k<GROUPS;k=k+1) begin
                    past_active[k]<=past_active[k-1];past_tags[k]<=past_tags[k-1];past_group[k]<=past_group[k-1];
                end
            end
        end
    end
endmodule

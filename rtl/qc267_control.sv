// One new word per visit. Each of the three slots keeps its own received
// word, pass count and syndrome verdict until the scheduled feedback edge.
module neon_qc267_control #(parameter GROUPS=12)(
    input wire clk,rst,force_six,input wire [1:0] available,
    input wire [2:0] inner_zero,outer_zero,
    output wire [1:0] grants,output wire [2:0] issued,first,retired,
    output wire [47:0] tags,retired_tags,output wire [8:0] passes,retired_passes,
    output reg [6:0] phase,output reg [3:0] visit_index,output wire fault);
    wire visit,late,bad;wire [3:0] group_number;
    reg [2:0] previous_active[0:GROUPS-1];
    reg [3:0] previous_group[0:GROUPS-1];
    reg [47:0] previous_tags[0:GROUPS-1];
    wire [2:0] verdict=phase==79 ? previous_active[GROUPS-1] : 3'd0;
    neon_qc_cyclic_admission #(.MAX_STARTS(1),.GROUPS(GROUPS)) control(
        clk,rst,1'b1,force_six,available,previous_group[GROUPS-1],verdict,inner_zero,outer_zero,
        previous_tags[GROUPS-1],visit,grants,issued,first,tags,passes,group_number,retired,retired_tags,retired_passes,late,bad);
    assign fault=late || bad;
    always @(posedge clk) begin
        if(rst) begin
            phase<=0;visit_index<=0;
            for(integer k=0;k<GROUPS;k=k+1) previous_active[k]<=0;
        end else begin
            if(phase==83) begin phase<=0;visit_index<=visit_index+1'b1;end else phase<=phase+1'b1;
            if(visit) begin
                previous_active[0]<=issued;previous_group[0]<=group_number;previous_tags[0]<=tags;
                for(integer k=1;k<GROUPS;k=k+1) begin
                    previous_active[k]<=previous_active[k-1];previous_group[k]<=previous_group[k-1];
                    previous_tags[k]<=previous_tags[k-1];
                end
            end
        end
    end
endmodule

module neon_qc267_layer_control #(parameter OFFSET=84)(
    input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [16*63-1:0] history,
    output wire [62:0] current,lookahead,output wire [6:0] local_phase,next_phase);
    localparam P=OFFSET%84, V=OFFSET/84;
    wire [6:0] ph1=phase==83?0:phase+1'b1;
    wire [3:0] vi1=visit_index+(phase==83);
    wire [3:0] from_visit=visit_index-V-(phase<P),next_visit=vi1-V-(ph1<P);
    assign local_phase=phase>=P ? phase-P : phase+84-P;
    assign next_phase=ph1>=P ? ph1-P : ph1+84-P;
    assign current=history[63*from_visit+:63],lookahead=history[63*next_visit+:63];
endmodule

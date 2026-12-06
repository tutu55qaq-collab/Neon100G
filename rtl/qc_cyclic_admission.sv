// A context returns to the same physical posterior and check-state cells
// after GROUPS visits. Each of its three packed words has its own lifetime.
module neon_qc_cyclic_admission #(parameter TAG_BITS=16,MAX_STARTS=3,GROUPS=14)(
    input wire clk,rst,advance,force_six,input wire [1:0] available_words,
    input wire [3:0] decision_group,input wire [2:0] decision_valid,inner_zero,outer_zero,
    input wire [3*TAG_BITS-1:0] decision_tags,
    output wire visit,output reg [1:0] take_count,output reg [2:0] active,first,
    output reg [3*TAG_BITS-1:0] tags,output reg [8:0] passes,output reg [3:0] group_number,
    output reg [2:0] retired,output reg [3*TAG_BITS-1:0] retired_tags,output reg [8:0] retired_passes,
    output reg late_decision,invalid_decision
);
    reg [6:0] phase;
    reg [TAG_BITS-1:0] next_tag;
    reg [GROUPS-1:0] live[0:2],waiting[0:2];
    reg [TAG_BITS-1:0] owner[0:2][0:GROUPS-1];
    reg [2:0] count[0:2][0:GROUPS-1];
    reg wheel_started;
    reg [3:0] wheel_phase;
    reg [2:0] wheel_epoch;
    assign visit=!rst && advance && phase==0;
    always @* begin
        take_count=0;active=0;first=0;tags=0;passes=0;
        if(visit) for(integer j=0;j<3;j=j+1) begin
            if(live[j][group_number] && !waiting[j][group_number]) begin
                active[j]=1;tags[j*TAG_BITS+:TAG_BITS]=owner[j][group_number];
                passes[3*j+:3]=count[j][group_number]+1'b1;
            end else if(!live[j][group_number] && take_count<available_words && take_count<MAX_STARTS &&
                 (!force_six || (wheel_phase[0]==wheel_epoch[0] && j==wheel_epoch[2:1]))) begin
                active[j]=1;first[j]=1;
                tags[j*TAG_BITS+:TAG_BITS]=next_tag+take_count;
                passes[3*j+:3]=1;take_count=take_count+1'b1;
            end
        end
    end
    always @(posedge clk) begin
        retired<=0;
        if(rst) begin
            phase<=0;group_number<=0;next_tag<=0;wheel_phase<=0;wheel_epoch<=0;wheel_started<=0;
            late_decision<=0;invalid_decision<=0;retired_tags<=0;retired_passes<=0;
            for(integer j=0;j<3;j=j+1) begin live[j]<=0;waiting[j]<=0;end
        end else if(advance) begin
            if(phase==83) begin phase<=0;group_number<=group_number==GROUPS-1 ? 0 : group_number+1'b1;end
            else phase<=phase+1'b1;
            if(visit) begin
                next_tag<=next_tag+take_count;
                if(wheel_started || |first) begin
                    wheel_started<=1;
                    if(wheel_phase==GROUPS-1) begin wheel_phase<=0;wheel_epoch<=wheel_epoch==5 ? 0 : wheel_epoch+1'b1;end
                    else wheel_phase<=wheel_phase+1'b1;
                end
            end
            for(integer j=0;j<3;j=j+1) begin
                if(decision_valid[j]) begin
                    if(decision_group<GROUPS && waiting[j][decision_group] &&
                       owner[j][decision_group]==decision_tags[TAG_BITS*j+:TAG_BITS]) begin
                        waiting[j][decision_group]<=0;
                        if((force_six && count[j][decision_group]==6) ||
                           (!force_six && (inner_zero[j] || count[j][decision_group]==7 ||
                             (count[j][decision_group]==6 && outer_zero[j])))) begin
                            live[j][decision_group]<=0;retired[j]<=1;
                            retired_tags[TAG_BITS*j+:TAG_BITS]<=owner[j][decision_group];
                            retired_passes[3*j+:3]<=count[j][decision_group];
                        end
                    end else invalid_decision<=1;
                end
                if(visit && waiting[j][group_number]) late_decision<=1;
                if(active[j]) begin
                    live[j][group_number]<=1;waiting[j][group_number]<=1;
                    owner[j][group_number]<=tags[TAG_BITS*j+:TAG_BITS];
                    count[j][group_number]<=passes[3*j+:3];
                end
            end
        end
    end
endmodule

// Permute each complete QC lift column before it enters the sample ring.
// Consecutive received beats can end anywhere within a column. The ring
// receives at most 28 chunks on each accepted clock, in column order.
module neon_qc_column_reorder #(parameter LIFT_MULTIPLIER=237, LOCAL_PIPE=0)(
    input wire clk,rst,in_valid,input wire [4:0] in_chunks,input wire [1791:0] in_data,
    output wire in_ready,input wire out_ready,output reg [4:0] out_chunks,output reg [1791:0] out_data
);
    wire advance=LOCAL_PIPE>=3 ? rst || out_ready : out_chunks==0 || out_ready;
    assign in_ready=!rst && advance && in_chunks<=28;
    // The pipeline enable already guards every state update. With the
    // elastic output queue, its credit only needs to drive clock enables.
    wire sample_ok=LOCAL_PIPE>=3 ? in_chunks<=28 : in_ready;
    wire [4:0] accepted=in_valid && sample_ok ? in_chunks : 0;
    reg [3:0] offset;
    wire [5:0] next_count={2'b0,offset}+{1'b0,accepted};
    reg [3:0] offset_a,offset_b;
    reg [1:0] complete_a,complete_b,complete_c;
    reg [31*64-1:0] low_shift;
    wire [31*64-1:0] low_value;
    wire [3:0] low_offset;
    wire [1:0] low_complete;
    if(LOCAL_PIPE) begin : local_shift
        reg [1791:0] received;
        reg [3:0] offset_in,offset_one;
        reg [1:0] complete_in,complete_one;
        always @(posedge clk) if(advance) begin
            received<=in_data;offset_in<=offset;offset_one<=offset_in;
            complete_in<=rst ? 0 : next_count[5:4];
            complete_one<=rst ? 0 : complete_in;
        end
        wire [31*64-1:0] straight={{192{1'b0}},received};
        wire [31*64-1:0] moved_one=straight<<64;
        wire [31*64-1:0] chosen_one;
        wire [31*64-1:0] moved_two=chosen_one<<128;
        for(genvar k=0;k<62;k=k+1) begin : half_chunk
            (* dont_touch="true" *) reg select_one,select_two;
            reg [31:0] one;
            always @(posedge clk) if(advance) begin
                select_one<=offset[0];select_two<=offset_in[1];
                one<=select_one ? moved_one[32*k+:32] : straight[32*k+:32];
            end
            assign chosen_one[32*k+:32]=one;
            assign low_value[32*k+:32]=select_two ? moved_two[32*k+:32] : one;
        end
        assign low_offset=offset_one,low_complete=complete_one;
    end else begin : original_shift
        assign low_value={192'd0,in_data} << {offset[1:0],6'b0};
        assign low_offset=offset,low_complete=next_count[5:4];
    end
    reg [43*64-1:0] both_shifts;
    wire [43*64-1:0] high_value;
    if(LOCAL_PIPE>=4) begin : upper_shift
        wire [55*64-1:0] extended={768'd0,low_shift,768'd0};
        for(genvar g=0;g<86;g=g+1) begin : local_select
            localparam BASE=768+32*g;
            (* dont_touch="true" *) reg [1:0] shift;
            always @(posedge clk) if(advance) shift<=low_offset[3:2];
            assign high_value[32*g+:32]=shift==0 ? extended[BASE+:32] :
                shift==1 ? extended[BASE-256+:32] : shift==2 ? extended[BASE-512+:32] : extended[BASE-768+:32];
        end
    end else assign high_value={768'd0,low_shift} << {offset_a[3:2],8'b0};
    reg [15*64-1:0] tail;
    wire [43*64-1:0] assembled;
    for(genvar j=0;j<43;j=j+1) begin : input_slot
        if(j<15) assign assembled[64*j+:64]=j<offset_b ? tail[64*j+:64] : both_shifts[64*j+:64];
        else assign assembled[64*j+:64]=both_shifts[64*j+:64];
    end
    wire [15*64-1:0] next_tail;
    wire [47*64-1:0] padded={256'd0,assembled};
    for(genvar j=0;j<15;j=j+1) begin : retain_partial_column
        for(genvar half=0;half<2;half=half+1) begin : half_chunk
            wire [1:0] count;
            if(LOCAL_PIPE>=4) begin : local_select
                (* dont_touch="true" *) reg [1:0] completed;
                always @(posedge clk) if(rst) completed<=0;else if(advance) completed<=complete_a;
                assign count=completed;
            end else assign count=complete_b;
            localparam BASE=64*j+32*half;
            assign next_tail[BASE+:32]=count==0 ? padded[BASE+:32] :
                count==1 ? padded[1024+BASE+:32] : padded[2048+BASE+:32];
        end
    end
    reg [2047:0] columns;
    wire [2047:0] permuted;
    for(genvar c=0;c<2;c=c+1) for(genvar z=0;z<256;z=z+1) begin : map_lift
        assign permuted[1024*c+4*((LIFT_MULTIPLIER*z)%256)+:4]=assembled[1024*c+4*z+:4];
    end

    // Carry at most twelve chunks between two full-width output beats.
    reg [1:0] spill_groups;
    reg [767:0] spill;
    wire [5:0] available={2'b0,spill_groups,2'b0}+{complete_c,4'b0};
    wire [44*64-1:0] positioned={768'b0,columns} << {spill_groups,8'b0};
    wire [44*64-1:0] stream;
    for(genvar j=0;j<44;j=j+1) begin : output_slot
        if(j<12) assign stream[64*j+:64]=j/4<spill_groups ? spill[64*j+:64] : positioned[64*j+:64];
        else assign stream[64*j+:64]=positioned[64*j+:64];
    end
    always @(posedge clk) begin
        if(rst) begin
            offset<=0;offset_a<=0;offset_b<=0;complete_a<=0;complete_b<=0;complete_c<=0;
            spill_groups<=0;out_chunks<=0;
        end else if(advance) begin
            offset<=next_count[3:0];offset_a<=low_offset;complete_a<=low_complete;
            low_shift<=low_value;
            offset_b<=offset_a;complete_b<=complete_a;
            both_shifts<=high_value;
            tail<=next_tail;columns<=permuted;complete_c<=complete_b;
            out_data<=stream[1791:0];out_chunks<=available>28 ? 5'd28 : available[4:0];
            spill<=stream[28*64+:768];spill_groups<=available>28 ? available[3:2]+1'b1 : 0;
        end
    end
endmodule

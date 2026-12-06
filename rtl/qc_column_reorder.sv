// Permute each complete QC lift column before it enters the sample ring.
// Consecutive received beats can end anywhere within a column. The ring
// receives at most 28 chunks on each accepted clock, in column order.
module neon_qc_column_reorder #(parameter LIFT_MULTIPLIER=237)(
    input wire clk,rst,in_valid,input wire [4:0] in_chunks,input wire [1791:0] in_data,
    output wire in_ready,input wire out_ready,output reg [4:0] out_chunks,output reg [1791:0] out_data
);
    wire advance=out_chunks==0 || out_ready;
    assign in_ready=!rst && advance && in_chunks<=28;
    wire [4:0] accepted=in_valid && in_ready ? in_chunks : 0;
    reg [3:0] offset;
    wire [5:0] next_count={2'b0,offset}+{1'b0,accepted};
    reg [3:0] offset_a,offset_b;
    reg [1:0] complete_a,complete_b,complete_c;
    reg [31*64-1:0] low_shift;
    reg [43*64-1:0] both_shifts;
    reg [15*64-1:0] tail;
    wire [43*64-1:0] assembled;
    for(genvar j=0;j<43;j=j+1) begin : input_slot
        if(j<15) assign assembled[64*j+:64]=j<offset_b ? tail[64*j+:64] : both_shifts[64*j+:64];
        else assign assembled[64*j+:64]=both_shifts[64*j+:64];
    end
    wire [15*64-1:0] next_tail;
    wire [47*64-1:0] padded={256'd0,assembled};
    for(genvar j=0;j<15;j=j+1) begin : retain_partial_column
        assign next_tail[64*j+:64]=complete_b==0 ? padded[64*j+:64] :
                     complete_b==1 ? padded[64*(16+j)+:64] : padded[64*(32+j)+:64];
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
            offset<=next_count[3:0];offset_a<=offset;complete_a<=next_count[5:4];
            low_shift<={192'd0,in_data} << {offset[1:0],6'b0};
            offset_b<=offset_a;complete_b<=complete_a;
            both_shifts<={768'd0,low_shift} << {offset_a[3:2],8'b0};
            tail<=next_tail;columns<=permuted;complete_c<=complete_b;
            out_data<=stream[1791:0];out_chunks<=available>28 ? 5'd28 : available[4:0];
            spill<=stream[28*64+:768];spill_groups<=available>28 ? available[3:2]+1'b1 : 0;
        end
    end
endmodule

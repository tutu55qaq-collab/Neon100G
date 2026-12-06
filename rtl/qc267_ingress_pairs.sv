// The column shifter finishes whole 256-LLR columns. The ring consequently
// writes groups of four 64-bit chunks, including spills across input beats.
// Read addresses advance only for committed data and reserve an output slot
// before a URAM request. The FIFO absorbs the fixed three-clock RAM latency.
module neon_qc267_ingress_pairs(input wire clk,rst,in_valid,input wire [4:0] in_chunks,
    input wire [1791:0] llrs,output wire in_ready,output wire out_valid,input wire ready,
    output wire [2047:0] pair_data,output wire fault);
    wire skid_space,bank_space;wire [4:0] count,bank_count;wire [1791:0] data,bank_data;
    neon_qc_column_reorder #(.LIFT_MULTIPLIER(1),.LOCAL_PIPE(4)) reorder(
        clk,rst,in_valid,in_chunks,llrs,in_ready,skid_space,count,data);
    neon_qc267_ring_skid queue(clk,rst,count,data,skid_space,bank_space,bank_count,bank_data);
    wire [4:0] committed=bank_space?bank_count:5'd0;
    reg [14:0] unread_groups;reg [3:0] reserved,filled,sent;
    reg [2:0] start_bank;reg [10:0] read_row;reg [9:0] word_group;
    wire [3:0] in_flight=reserved-sent;
    wire [2:0] take=rst || in_flight>=8 ? 3'd0 : unread_groups>=7 ? 3'd7 : unread_groups[2:0];
    wire [3:0] next_bank={1'b0,start_bank}+take;
    wire [10:0] next_group={1'b0,word_group}+take;
    wire [27:0] requests,returned;wire [307:0] rows;wire [1791:0] ram;
    for(genvar g=0;g<7;g=g+1) begin : bank_group
        wire wrap=g<start_bank;
        wire [2:0] distance=(wrap?g+7:g)-start_bank;
        assign requests[4*g+:4]={4{distance<take}};
        for(genvar b=0;b<4;b=b+1) assign rows[11*(4*g+b)+:11]=read_row+wrap;
    end
    wire release_fault;
    neon_qc_cyclic_channel #(.HARD_OUTPUT(1)) ring(clk,rst,|bank_count,bank_count,bank_data,bank_space,
        {3'd0,next_group[10]},requests,rows,returned,ram,release_fault);
    reg [2:0] offsets[0:2],sizes[0:2];reg bad;
    wire accept;wire any_return=|returned;
    wire [1791:0] ordered;
    for(genvar g=0;g<7;g=g+1) begin : read_order
        wire [3:0] index=g+{1'b0,offsets[2]};
        wire [2:0] bank=index>=7?index-7:index;
        assign ordered[256*g+:256]=ram[256*bank+:256];
    end
    (* ram_style="distributed" *) reg [1794:0] answers[0:7];
    wire [1794:0] head=answers[sent[2:0]];
    wire buffered=sent!=filled;
    neon_qc_pair_buffer #(.INPUT_CHUNKS(28)) align(clk,rst,buffered,{head[1794:1792],2'b0},
        head[1791:0],accept,out_valid,ready,pair_data);
    always @(posedge clk) begin
        if(rst) begin
            reserved<=0;filled<=0;sent<=0;unread_groups<=0;word_group<=0;start_bank<=0;read_row<=0;bad<=0;
            for(integer i=0;i<3;i=i+1) begin offsets[i]<=0;sizes[i]<=0;end
        end else begin
            unread_groups<=unread_groups+committed[4:2]-take;
            start_bank<=next_bank>=7?next_bank-7:next_bank;read_row<=read_row+(next_bank>=7);
            word_group<=next_group[9:0];
            offsets[0]<=start_bank;sizes[0]<=take;
            for(integer i=1;i<3;i=i+1) begin offsets[i]<=offsets[i-1];sizes[i]<=sizes[i-1];end
            if(take!=0) reserved<=reserved+1'b1;
            if(any_return) begin answers[filled[2:0]]<={sizes[2],ordered};filled<=filled+1'b1;end
            if(buffered && accept) sent<=sent+1'b1;
            if((any_return!=(|sizes[2])) || committed[1:0]!=0) bad<=1;
        end
    end
    assign fault=bad || release_fault;
endmodule

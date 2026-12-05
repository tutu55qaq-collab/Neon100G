// A low-duty-cycle 16-lift engine receives a complete pair of 256-nibble
// columns at ingress. Two raw RAMs supply four 16-nibble fragments per clock
// to local first-use banks, already aligned to the frozen QC row.
module neon_qc_channel_scatter #(parameter C=4)(
    input wire clk,rst,load,input wire [$clog2(C)-1:0] load_ctx,
    input wire [6:0] pair_index,input wire [2047:0] channel_pair,
    output reg occupied,done,output reg [$clog2(C)-1:0] completed_ctx,
    input wire issue,input wire [$clog2(C)-1:0] ctx,input wire [4:0] layer,
    input wire [3:0] grp,output wire [1855:0] received
);
    `include "rtl/qc_link_layout.svh"
    `include "rtl/qc_matrix_geometry.svh"
    `include "rtl/qc_scatter_layout.svh"
    localparam INPUT_WORD=0,PRIME=1,COPY=2,DRAIN=3;
    reg [1:0] state;
    reg [5:0] pair_group;
    reg [3:0] segment;
    wire [6:0] input_position=qc_scatter_place(pair_index);
    wire fetching=state==PRIME || (state==COPY && segment==15 && pair_group!=63);
    wire [5:0] fetch_group=state==PRIME?6'd0:pair_group+1'b1;
    reg send;reg [3:0] send_group;
    reg [35:0] plan[0:927];
    initial $readmemh("rtl/qc_link_banks.mem",plan);
    reg [63:0] fragment[0:3];
    reg [4:0] target_bank[0:3],target_slot[0:3];
    for(genvar k=0;k<2;k=k+1) begin : staging
        (* ram_style="block" *) reg [2047:0] ram[0:63];
        reg [2047:0] q;
        always @(posedge clk) begin
            if(load && input_position[6]==k) ram[input_position[5:0]]<=channel_pair;
            if(fetching) q<=ram[fetch_group];
        end
        wire [6:0] pair_no=qc_scatter_pair(2*pair_group+k);
        for(genvar p=0;p<2;p=p+1) begin : column
            localparam PORT=2*k+p;
            wire [7:0] id={pair_no,p[0]};
            wire [7:0] start={segment,4'b0}+qc_first_shift(id);
            wire [1023:0] natural=q[1024*p+:1024];
            always @(posedge clk) if(state==COPY) begin
                fragment[PORT]<={natural,natural}>>(4*start);
                target_bank[PORT]<=qc_link_first_bank(id);
                target_slot[PORT]<=qc_link_load_slot(id);
            end
        end
    end
    always @(posedge clk) begin
        if(rst) begin state<=INPUT_WORD;occupied<=0;done<=0;send<=0;pair_group<=0;segment<=0;completed_ctx<=0;end
        else begin
            done<=0;send<=state==COPY;send_group<=segment;
            if(load) begin
                occupied<=1;
                if(pair_index==127) begin completed_ctx<=load_ctx;state<=PRIME;pair_group<=0;segment<=0;end
            end
            if(state==PRIME) state<=COPY;
            if(state==COPY) begin
                segment<=segment+1'b1;
                if(segment==15) begin
                    pair_group<=pair_group+1'b1;
                    if(pair_group==63) state<=DRAIN;
                end
            end
            if(state==DRAIN) begin state<=INPUT_WORD;done<=1;occupied<=0;end
        end
    end
    for(genvar b=0;b<29;b=b+1) begin : bank
        wire [35:0] desc=plan[32*b+layer];
        wire [7:0] col=desc[33:26];
        wire [63:0] q[0:1];reg odd;
        always @(posedge clk) if(issue) odd<=col[0];
        for(genvar p=0;p<2;p=p+1) begin : parity
            localparam S=qc_link_load_count(2*b+p);
            if(S!=0) begin : present
                wire a=target_bank[p]==b,c=target_bank[2+p]==b;
                wire [4:0] slot=c?target_slot[2+p]:target_slot[p];
                wire [$clog2(C*S*16)-1:0] wa=(completed_ctx*S+slot)*16+send_group;
                wire [$clog2(C*S*16)-1:0] ra=(ctx*S+qc_link_load_slot(col))*16+grp;
                (* ram_style="block" *) reg [63:0] memory[0:C*S*16-1];reg [63:0] result;
                always @(posedge clk) begin
                    if(send && (a || c)) memory[wa]<=c?fragment[2+p]:fragment[p];
                    if(issue && desc[35] && desc[34] && col[0]==p) result<=memory[ra];
                end
                assign q[p]=result;
            end else assign q[p]=0;
        end
        assign received[64*b+:64]=odd?q[1]:q[0];
    end
endmodule

// The three independent check slots finish out of order. Each new tag takes
// one free ticket in its own write bank. Group 56 releases the ticket only
// after the complete word has actually crossed the BCH input handshake.
module neon_qc267_retirement #(parameter TICKETS=16)(
    input wire clk,rst,input wire [2:0] first,retired,input wire [47:0] tags,retired_tags,
    input wire [8:0] retired_passes,input wire [2:0] scan_valid,input wire [47:0] scan_tags,
    input wire [5:0] scan_group,input wire [3068:0] scan_hard,
    output wire slots_available,output reg fault,
    output wire valid,input wire ready,output wire [1022:0] hard,
    output wire [15:0] read_tag,output wire [2:0] read_passes,output wire [5:0] read_group);
    reg [1:0] lane_of[0:63];reg [3:0] ticket_of[0:63];reg [2:0] rounds[0:63];
    reg [63:0] complete;reg [15:0] next_tag;reg [5:0] group_no;
    reg [15:0] occupied[0:2];
    wire [1:0] lane=lane_of[next_tag[5:0]];
    wire [3:0] ticket=ticket_of[next_tag[5:0]];
    reg have_data;reg [1:0] buffered_lane;reg [15:0] buffered_tag;
    reg [5:0] buffered_group;reg [2:0] buffered_pass;
    wire issue=complete[next_tag[5:0]] && (!have_data || ready);
    wire release_word=valid && ready && buffered_group==56;
    wire [1022:0] bank_data[0:2];
    assign hard=bank_data[buffered_lane];assign valid=have_data;
    assign read_tag=buffered_tag;assign read_group=buffered_group;assign read_passes=buffered_pass;
    assign slots_available=!( &occupied[0][TICKETS-1:0] || &occupied[1][TICKETS-1:0] ||
                              &occupied[2][TICKETS-1:0] );
    function automatic [3:0] empty_ticket(input [15:0] used);
        begin empty_ticket=0;for(integer k=TICKETS-1;k>=0;k=k-1) if(!used[k]) empty_ticket=k;end
    endfunction
    for(genvar j=0;j<3;j=j+1) begin : bank
        wire [3:0] fresh_ticket=empty_ticket(occupied[j]);
        wire [5:0] grant_id=tags[16*j+:6],saved_id=scan_tags[16*j+:6];
        wire [5:0] finish_id=retired_tags[16*j+:6];
        wire [9:0] wa=ticket_of[saved_id]*57+scan_group,ra=ticket*57+group_no;
        (* ram_style="block" *) reg [1022:0] contents[0:TICKETS*57-1];
        reg [1022:0] q;
        always @(posedge clk) begin
            if(scan_valid[j]) contents[wa]<=scan_hard[1023*j+:1023];
            if(issue && lane==j) q<=contents[ra];
            if(rst) occupied[j]<=0;
            else begin
                if(first[j]) occupied[j][fresh_ticket]<=1;
                if(release_word && buffered_lane==j) occupied[j][ticket_of[buffered_tag[5:0]]]<=0;
            end
        end
        assign bank_data[j]=q;
    end
    always @(posedge clk) begin
        if(rst) begin complete<=0;next_tag<=0;group_no<=0;have_data<=0;fault<=0;end
        else begin
            if(!have_data || ready) have_data<=issue;
            if(issue) begin
                buffered_lane<=lane;buffered_tag<=next_tag;buffered_group<=group_no;buffered_pass<=rounds[next_tag[5:0]];
                if(group_no==56) begin group_no<=0;next_tag<=next_tag+1'b1;complete[next_tag[5:0]]<=0;end
                else group_no<=group_no+1'b1;
            end
            for(integer j=0;j<3;j=j+1) begin
                if(first[j]) begin
                    lane_of[tags[16*j+:6]]<=j;ticket_of[tags[16*j+:6]]<=empty_ticket(occupied[j]);
                    if(&occupied[j][TICKETS-1:0]) fault<=1;
                end
                if(retired[j]) begin
                    complete[retired_tags[16*j+:6]]<=1;
                    rounds[retired_tags[16*j+:6]]<=retired_passes[3*j+:3];
                    if(complete[retired_tags[16*j+:6]]) fault<=1;
                end
            end
        end
    end
endmodule

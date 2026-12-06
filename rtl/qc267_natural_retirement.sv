// Record the physical lane and RAM ticket of each admitted word. Reserve
// eight-cycle RAM responses in the FIFO before issuing a natural read.
module neon_qc267_natural_retirement(input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [2:0] issued,first,retired,input wire [47:0] tags,retired_tags,input wire [8:0] retired_passes,
    output reg [239:0] history,output wire slots_available,output reg fault,
    output wire request,output wire [1:0] read_lane,output wire [3:0] read_slot,output reg [6:0] read_pair,
    input wire return_valid,input wire [511:0] return_data,
    output wire out_valid,input wire ready,output wire [511:0] hard,output wire [15:0] emitted_tag,
    output wire [2:0] emitted_passes,output wire [6:0] emitted_pair);
    reg [1:0] owner[0:63];reg [3:0] ticket[0:63];reg [2:0] rounds[0:63];
    reg [63:0] complete;reg [15:0] occupied[0:2];reg [15:0] next_tag;
    assign slots_available=!( (&occupied[0]) || (&occupied[1]) || (&occupied[2]) );
    assign read_lane=owner[next_tag[5:0]],read_slot=ticket[next_tag[5:0]];
    reg [4:0] issue_ptr,write_ptr,read_ptr;
    wire [4:0] reserved=issue_ptr-read_ptr;
    assign request=!rst && complete[next_tag[5:0]] && reserved<16;
    reg [25:0] metadata[0:7];reg [7:0] expected;
    (* ram_style="distributed" *) reg [537:0] fifo[0:15];
    assign out_valid=write_ptr!=read_ptr;
    assign {emitted_tag,emitted_passes,emitted_pair,hard}=fifo[read_ptr[3:0]];
    function automatic [3:0] free_slot(input [15:0] used);
        begin free_slot=0;for(integer k=15;k>=0;k=k-1) if(!used[k]) free_slot=k;end
    endfunction
    wire [14:0] new_context;
    assign new_context[2:0]=issued;
    for(genvar j=0;j<3;j=j+1) begin : grant
        wire [3:0] free_id=free_slot(occupied[j]);
        wire [5:0] tag=tags[16*j+:6];
        assign new_context[3+4*j+:4]=first[j]?free_id:ticket[tag];
        always @(posedge clk) begin
            if(rst) occupied[j]<=0;
            else begin
                if(first[j]) occupied[j][free_id]<=1;
                if(request && read_pair==113 && read_lane==j) occupied[j][read_slot]<=0;
            end
        end
    end
    always @(posedge clk) begin
        if(rst) begin
            history<=0;complete<=0;next_tag<=0;read_pair<=0;expected<=0;
            issue_ptr<=0;write_ptr<=0;read_ptr<=0;fault<=0;
        end else begin
            if(phase==0) history[15*visit_index+:15]<=new_context;
            expected<={expected[6:0],request};
            if(return_valid!=expected[7]) fault<=1;
            metadata[0]<={next_tag,rounds[next_tag[5:0]],read_pair};
            for(integer k=1;k<8;k=k+1) metadata[k]<=metadata[k-1];
            if(request) begin
                issue_ptr<=issue_ptr+1'b1;
                if(read_pair==113) begin next_tag<=next_tag+1'b1;read_pair<=0;complete[next_tag[5:0]]<=0;end
                else read_pair<=read_pair+1'b1;
            end
            if(return_valid) begin fifo[write_ptr[3:0]]<={metadata[7],return_data};write_ptr<=write_ptr+1'b1;end
            if(out_valid && ready) read_ptr<=read_ptr+1'b1;
            for(integer j=0;j<3;j=j+1) begin
                if(first[j]) begin
                    if(&occupied[j]) fault<=1;
                    owner[tags[16*j+:6]]<=j;ticket[tags[16*j+:6]]<=free_slot(occupied[j]);
                end
                if(retired[j]) begin
                    if(complete[retired_tags[16*j+:6]]) fault<=1;
                    complete[retired_tags[16*j+:6]]<=1;rounds[retired_tags[16*j+:6]]<=retired_passes[3*j+:3];
                end
            end
        end
    end
endmodule

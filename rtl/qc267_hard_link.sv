// One skid word allows the reverse credit to be registered locally.
module neon_qc267_hard_link(input wire clk,rst,iv,input wire [511:0] data,output wire ir,
    output wire ov,input wire ready,output wire [511:0] hard);
    reg [511:0] head,spill;reg live,full;
    assign ir=!rst && !full,ov=live,hard=head;
    always @(posedge clk) begin
        if(rst) begin live<=0;full<=0;end
        else if(full && ready) begin head<=spill;full<=0;end
        else if(iv && ir && (!live || ready)) begin head<=data;live<=1;end
        else if(iv && ir) begin spill<=data;full<=1;end
        else if(ready) live<=0;
    end
endmodule

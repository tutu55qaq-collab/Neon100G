// Delay partial parities on the 64 enabled clocks of each 84-clock visit.
module neon_qc267_quad_delay #(parameter D=1)(input wire clk,enable,input wire [2:0] bits,output wire [2:0] q);
    (* shreg_extract="yes" *) reg [2:0] pipe[0:D-1];
    always @(posedge clk) if(enable) begin
        pipe[0]<=bits;
        for(integer n=1;n<D;n=n+1) pipe[n]<=pipe[n-1];
    end
    assign q=pipe[D-1];
endmodule

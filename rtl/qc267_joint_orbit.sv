// For the regular posterior ports the positive and negative increments
// together take at most four distinct values across the 84 issue phases.
// Register and address latencies match neon_qc_orbit_step.
module neon_qc267_joint_orbit #(
    parameter W=10, G=1,
    parameter [167:0] PHASE_CODES=0,
    parameter [8*(W+1)-1:0] INCREMENTS=0,
    parameter [G*W-1:0] LOWER=0, UPPER=0
)(input wire clk,rst,advance,input wire [6:0] phase,output reg [W-1:0] address);
    wire [1:0] code;
    neon_qc_phase_table #(.W(2),.TABLE(PHASE_CODES)) pair_code(phase,code);
    reg [W:0] rotating[0:G-1];
    reg starting;
    wire [W:0] current=starting ? 0 : rotating[G-1];
    wire [2:0] selection={code,current[W]};
    wire [W:0] increment=INCREMENTS[(W+1)*selection+:W+1];
    always @(posedge clk) if(advance) begin
        rotating[0]<=current+increment;
        for(integer j=1;j<G;j=j+1) rotating[j]<=rotating[j-1];
    end
    localparam GROUP_BITS=G==1 ? 1 : $clog2(G);
    wire [GROUP_BITS-1:0] group_number;
    if(G==1) assign group_number=0;
    else if((G&(G-1))==0) assign group_number=phase[GROUP_BITS-1:0];
    else begin : group_phase
        function automatic [84*GROUP_BITS-1:0] phase_groups();
            for(integer p=0;p<84;p=p+1) phase_groups[p*GROUP_BITS+:GROUP_BITS]=p%G;
        endfunction
        neon_qc_phase_table #(.W(GROUP_BITS),.TABLE(phase_groups())) decode(phase,group_number);
    end
    reg [GROUP_BITS-1:0] group_q;
    reg negative_q;
    reg [W-1:0] relative,resolved;
    wire [W-1:0] base=negative_q ? UPPER[W*group_q+:W] : LOWER[W*group_q+:W];
    always @(posedge clk) begin
        if(rst) starting<=1;
        else if(advance) begin
            if(phase==G-1) starting<=0;
            relative<=current[W-1:0];negative_q<=current[W];group_q<=group_number;
            resolved<=relative+base;address<=resolved;
        end
    end
endmodule

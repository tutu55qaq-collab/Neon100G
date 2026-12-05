// One write and one read per hard port. The phase page and 16-entry visit
// ring keep every transport packet live until its scheduled consumer reads.
`include "rtl/qc_phase_config.svh"
module neon_qc_phase_fabric(
    input wire clk,input wire [4:0] phase,input wire [3:0] visit_number,
    input wire [`QC_PHASE_WIDTH-1:0] write_values,output wire [`QC_PHASE_WIDTH-1:0] read_values
);
    localparam ULTRAS=`QC_PHASE_ULTRAS,PORTS=`QC_PHASE_PORTS;
    reg [10:0] schedule[0:32*PORTS-1];
    initial $readmemh("rtl/phase_transport.mem",schedule);
    wire [8:0] wa={phase,visit_number};
    for(genvar b=0;b<PORTS;b=b+1) begin : bank
        localparam W=b<ULTRAS?72:36, OFFSET=b<ULTRAS?72*b:72*ULTRAS+36*(b-ULTRAS);
        wire [10:0] descriptor=schedule[32*b+phase];
        wire [3:0] prior=visit_number-descriptor[3:0];
        wire [8:0] ra={descriptor[8:4],prior};
        reg [W-1:0] q;
        if(b<ULTRAS) begin : ultra_port
            (* ram_style="ultra" *) reg [W-1:0] data[0:447];
            always @(posedge clk) begin
                if(descriptor[10]) data[wa]<=write_values[OFFSET+:W];
                if(descriptor[9]) q<=data[ra];
            end
        end else begin : bram_port
            (* ram_style="block" *) reg [W-1:0] data[0:447];
            always @(posedge clk) begin
                if(descriptor[10]) data[wa]<=write_values[OFFSET+:W];
                if(descriptor[9]) q<=data[ra];
            end
        end
        assign read_values[OFFSET+:W]=q;
    end
endmodule

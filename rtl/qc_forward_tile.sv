// The posterior write port is driven only by the preceding layer. Each fixed
// edge reads its true cyclic offset from a two-page local buffer. The check
// message remains at its own layer across passes of up to 64 in-flight words.
module neon_qc_forward_tile #(parameter LANES=8,PACK_POST=0,POST_MEM=0,MSG_MEM=2,EXPLICIT_CARRY=1,THRESHOLD_MIN=0,parameter [231:0] SHIFTS=0,
    parameter [86:0] POST_WIDTHS={29{3'd7}},CAVITY_WIDTHS={29{3'd7}})(
    input wire clk,rst,input wire write_valid,write_page,input wire [$clog2(256/LANES)-1:0] write_group,
    input wire [LANES*203-1:0] input_columns,input wire issue,read_page,input wire [$clog2(256/LANES)-1:0] read_group,
    input wire [5:0] context_id,input wire first_pass,degree29,
    output wire out_valid,output wire [$clog2(256/LANES)+5:0] updated_address,
    output wire [LANES*203-1:0] posterior_out,output wire [LANES*40-1:0] state_out
);
    wire [LANES*203-1:0] aligned;
    localparam integer GROUPS=256/LANES, GROUP_BITS=$clog2(GROUPS);
    function automatic integer stored_width(input integer edge_index);
        stored_width=PACK_POST?$unsigned(POST_WIDTHS[3*edge_index+:3]):7;
    endfunction
    // All entries in a bank read the same group address. Pack just the
    // losslessly bounded posterior bits of each edge into its RAM word.
    function automatic integer preceding_bits(input integer stop,angle);
        integer k;
        begin
            preceding_bits=0;
            for(k=0;k<stop;k=k+1)
                if((($unsigned(SHIFTS[8*(k/LANES)+:8])+k%LANES)/LANES)%GROUPS==angle)
                    preceding_bits=preceding_bits+stored_width(k/LANES);
        end
    endfunction
    for(genvar angle=0;angle<GROUPS;angle=angle+1) begin : phase_bank
        localparam integer WIDTH=preceding_bits(29*LANES,angle);
        if(WIDTH>0) begin
            wire [GROUP_BITS-1:0] rotated=read_group+angle;
            wire [GROUP_BITS:0] ra={read_page,rotated},wa={write_page,write_group};
            wire [WIDTH-1:0] incoming,q;
            for(genvar e=0;e<29;e=e+1) begin
                for(genvar z=0;z<LANES;z=z+1) begin
                    localparam integer OFFSET=SHIFTS[8*e+:8]+z;
                    if((OFFSET/LANES)%GROUPS==angle) begin
                        localparam integer INDEX=preceding_bits(LANES*e+z,angle),W=stored_width(e);
                        assign incoming[INDEX+:W]=input_columns[7*(LANES*e+OFFSET%LANES)+:W];
                        assign aligned[203*z+7*e+:7]={{(7-W){q[INDEX+W-1]}},q[INDEX+:W]};
                    end
                end
            end
            if(POST_MEM==0) begin : fabric
                (* ram_style="distributed" *) reg [WIDTH-1:0] mem[0:2*GROUPS-1];reg [WIDTH-1:0] value;
                always @(posedge clk) begin if(write_valid) mem[wa]<=incoming;if(issue) value<=mem[ra];end
                assign q=value;
            end else if(POST_MEM==1) begin : block_ram
                (* ram_style="block" *) reg [WIDTH-1:0] mem[0:2*GROUPS-1];reg [WIDTH-1:0] value;
                always @(posedge clk) begin if(write_valid) mem[wa]<=incoming;if(issue) value<=mem[ra];end
                assign q=value;
            end else begin : ultra_ram
                (* ram_style="ultra" *) reg [WIDTH-1:0] mem[0:2*GROUPS-1];reg [WIDTH-1:0] value;
                always @(posedge clk) begin if(write_valid) mem[wa]<=incoming;if(issue) value<=mem[ra];end
                assign q=value;
            end
        end
    end
    wire [GROUP_BITS+5:0] address={context_id,read_group};
    wire [LANES*40-1:0] old;
    if(MSG_MEM==2) begin : message_uram
        (* ram_style="ultra" *) reg [LANES*40-1:0] mem[0:64*GROUPS-1];reg [LANES*40-1:0] q;
        always @(posedge clk) begin if(out_valid) mem[updated_address]<=state_out;if(issue) q<=mem[address];end
        assign old=q;
    end else begin : message_bram
        (* ram_style="block" *) reg [LANES*40-1:0] mem[0:64*GROUPS-1];reg [LANES*40-1:0] q;
        always @(posedge clk) begin if(out_valid) mem[updated_address]<=state_out;if(issue) q<=mem[address];end
        assign old=q;
    end
    reg rv,clean,full;reg [GROUP_BITS+5:0] ra;
    always @(posedge clk) begin rv<=issue && !rst;clean<=first_pass;full<=degree29;ra<=address;end
    neon_qc_delay #(.WIDTH(GROUP_BITS+6),.DEPTH(6)) address_delay(clk,ra,updated_address);
    wire [LANES-1:0] valid;
    for(genvar z=0;z<LANES;z=z+1) begin : lifted
        neon_qc_min_sum_lane #(.EXPLICIT_CARRY(EXPLICIT_CARRY),.THRESHOLD_MIN(THRESHOLD_MIN),.POST_WIDTHS(POST_WIDTHS),.CAVITY_WIDTHS(CAVITY_WIDTHS))
            check_node(clk,rst,rv,full,aligned[203*z+:203],
            clean?40'd0:old[40*z+:40],valid[z],posterior_out[203*z+:203],state_out[40*z+:40]);
    end
    assign out_valid=valid[0];
endmodule

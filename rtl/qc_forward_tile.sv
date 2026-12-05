// The posterior write port is driven only by the preceding layer. Each fixed
// edge reads its true cyclic offset from a two-page local buffer. The check
// message remains at its own layer across passes of up to 64 in-flight words.
module neon_qc_forward_tile #(parameter POST_MEM=0,MSG_MEM=2,EXPLICIT_CARRY=1,THRESHOLD_MIN=0,parameter [231:0] SHIFTS=0,
    parameter [86:0] POST_WIDTHS={29{3'd7}},CAVITY_WIDTHS={29{3'd7}})(
    input wire clk,rst,input wire write_valid,write_page,input wire [4:0] write_group,
    input wire [1623:0] input_columns,input wire issue,read_page,input wire [4:0] read_group,
    input wire [5:0] context_id,input wire first_pass,degree29,
    output wire out_valid,output wire [10:0] updated_address,
    output wire [1623:0] posterior_out,output wire [319:0] state_out
);
    wire [1623:0] aligned;
    function automatic integer preceding(input integer stop,angle);
        integer k;
        begin
            preceding=0;
            for(k=0;k<stop;k=k+1)
                if((($unsigned(SHIFTS[8*(k/8)+:8])+k%8)/8)%32==angle) preceding=preceding+1;
        end
    endfunction
    for(genvar angle=0;angle<32;angle=angle+1) begin : phase_bank
        localparam integer COUNT=preceding(232,angle);
        if(COUNT>0) begin
            wire [4:0] rotated=read_group+angle;
            wire [5:0] ra={read_page,rotated},wa={write_page,write_group};
            wire [COUNT*7-1:0] incoming,q;
            for(genvar e=0;e<29;e=e+1) begin
                for(genvar z=0;z<8;z=z+1) begin
                    localparam integer OFFSET=SHIFTS[8*e+:8]+z;
                    if((OFFSET/8)%32==angle) begin
                        localparam integer INDEX=preceding(8*e+z,angle);
                        assign incoming[7*INDEX+:7]=input_columns[7*(8*e+OFFSET%8)+:7];
                        assign aligned[203*z+7*e+:7]=q[7*INDEX+:7];
                    end
                end
            end
            if(POST_MEM==0) begin : fabric
                (* ram_style="distributed" *) reg [COUNT*7-1:0] mem[0:63];reg [COUNT*7-1:0] value;
                always @(posedge clk) begin if(write_valid) mem[wa]<=incoming;if(issue) value<=mem[ra];end
                assign q=value;
            end else if(POST_MEM==1) begin : block_ram
                (* ram_style="block" *) reg [COUNT*7-1:0] mem[0:63];reg [COUNT*7-1:0] value;
                always @(posedge clk) begin if(write_valid) mem[wa]<=incoming;if(issue) value<=mem[ra];end
                assign q=value;
            end else begin : ultra_ram
                (* ram_style="ultra" *) reg [COUNT*7-1:0] mem[0:63];reg [COUNT*7-1:0] value;
                always @(posedge clk) begin if(write_valid) mem[wa]<=incoming;if(issue) value<=mem[ra];end
                assign q=value;
            end
        end
    end
    wire [10:0] address={context_id,read_group};
    wire [319:0] old;
    if(MSG_MEM==2) begin : message_uram
        (* ram_style="ultra" *) reg [319:0] mem[0:2047];reg [319:0] q;
        always @(posedge clk) begin if(out_valid) mem[updated_address]<=state_out;if(issue) q<=mem[address];end
        assign old=q;
    end else begin : message_bram
        (* ram_style="block" *) reg [319:0] mem[0:2047];reg [319:0] q;
        always @(posedge clk) begin if(out_valid) mem[updated_address]<=state_out;if(issue) q<=mem[address];end
        assign old=q;
    end
    reg rv,clean,full;reg [10:0] ra;
    always @(posedge clk) begin rv<=issue && !rst;clean<=first_pass;full<=degree29;ra<=address;end
    neon_qc_delay #(.WIDTH(11),.DEPTH(6)) address_delay(clk,ra,updated_address);
    wire [7:0] valid;
    for(genvar z=0;z<8;z=z+1) begin : lifted
        neon_qc_min_sum_lane #(.EXPLICIT_CARRY(EXPLICIT_CARRY),.THRESHOLD_MIN(THRESHOLD_MIN),.POST_WIDTHS(POST_WIDTHS),.CAVITY_WIDTHS(CAVITY_WIDTHS))
            check_node(clk,rst,rv,full,aligned[203*z+:203],
            clean?40'd0:old[40*z+:40],valid[z],posterior_out[203*z+:203],state_out[40*z+:40]);
    end
    assign out_valid=valid[0];
endmodule

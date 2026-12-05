// Eight lifted checks updating a local, prealigned layer. One read and one
// feedback write of the complete posterior and compressed message row per clock.
// Inter-layer permutations and word queues live outside this physical test tile.
module neon_qc_local_tile #(parameter MEMORY=0,EXPLICIT_CARRY=1)(
    input wire clk,rst,load_valid,run_valid,use_edge28,input wire [4:0] address,
    input wire [1623:0] initial_posterior,input wire [319:0] initial_state,
    output wire out_valid,output wire [4:0] updated_address,
    output wire [1623:0] posterior_out,output wire [319:0] state_out
);
    localparam WIDTH=1944;
    wire [WIDTH-1:0] input_row={initial_state,initial_posterior};
    wire [WIDTH-1:0] feedback={state_out,posterior_out};
    wire write_en=!rst && (load_valid || out_valid);
    wire [4:0] write_address=load_valid?address:updated_address;
    wire [WIDTH-1:0] write_data=load_valid?input_row:feedback;
    wire [WIDTH-1:0] stored;
    if(MEMORY==0) begin : fabric
        (* ram_style="distributed" *) reg [WIDTH-1:0] mem[0:31];
        reg [WIDTH-1:0] q;
        always @(posedge clk) begin if(write_en) mem[write_address]<=write_data;if(run_valid) q<=mem[address];end
        assign stored=q;
    end else if(MEMORY==1) begin : block_ram
        (* ram_style="block" *) reg [WIDTH-1:0] mem[0:31];
        reg [WIDTH-1:0] q;
        always @(posedge clk) begin if(write_en) mem[write_address]<=write_data;if(run_valid) q<=mem[address];end
        assign stored=q;
    end else begin : ultra_ram
        (* ram_style="ultra" *) reg [WIDTH-1:0] mem[0:31];
        reg [WIDTH-1:0] q;
        always @(posedge clk) begin if(write_en) mem[write_address]<=write_data;if(run_valid) q<=mem[address];end
        assign stored=q;
    end
    reg read_valid,full;reg [4:0] read_address;
    always @(posedge clk) begin
        read_valid<=run_valid && !rst;full<=use_edge28;read_address<=address;
    end
    neon_qc_delay #(.WIDTH(5),.DEPTH(6)) address_delay(clk,read_address,updated_address);
    wire [7:0] valid;
    for(genvar z=0;z<8;z=z+1) begin : lifted
        neon_qc_min_sum_lane #(.EXPLICIT_CARRY(EXPLICIT_CARRY)) compute(clk,rst,read_valid,full,
            stored[203*z+:203],stored[1624+40*z+:40],valid[z],posterior_out[203*z+:203],state_out[40*z+:40]);
    end
    assign out_valid=valid[0];
endmodule

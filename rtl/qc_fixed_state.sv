// The same physical check consumes its old 38-bit state 356 active clocks
// after producing it. Every lane shares the addresses, including layer 28.
module neon_qc_fixed_state #(parameter LOCAL_REGS=0)(
    input wire clk,rst,advance,input wire [10335:0] new_states,output wire [10335:0] old_states
);
    localparam W=272*38,SLICES=(W+71)/72,DELAY=LOCAL_REGS?354:356;
    reg [8:0] write_addr,read_addr;
    always @(posedge clk) begin
        if(rst) begin write_addr<=0;read_addr<=512-DELAY;end
        else if(advance) begin write_addr<=write_addr+1'b1;read_addr<=read_addr+1'b1;end
    end
    wire [W-1:0] to_ram;
    wire [SLICES*72-1:0] data_in={{(SLICES*72-W){1'b0}},to_ram};
    wire [SLICES*72-1:0] data_out;
    for(genvar b=0;b<SLICES;b=b+1) begin : banks
        URAM288_BASE ram(.CLK(clk),.SLEEP(1'b0),
            .ADDR_A({14'd0,write_addr}),.EN_A(advance && !rst),.RDB_WR_A(1'b1),
            .DIN_A(data_in[72*b+:72]),.BWE_A(9'h1ff),.RST_A(1'b0),
            .ADDR_B({14'd0,read_addr}),.EN_B(advance && !rst),.RDB_WR_B(1'b0),
            .DIN_B(72'd0),.BWE_B(9'd0),.RST_B(1'b0),.DOUT_B(data_out[72*b+:72]),
            .OREG_CE_A(1'b1),.OREG_CE_B(1'b1),.OREG_ECC_CE_A(1'b1),.OREG_ECC_CE_B(1'b1),
            .INJECT_SBITERR_A(1'b0),.INJECT_SBITERR_B(1'b0),.INJECT_DBITERR_A(1'b0),.INJECT_DBITERR_B(1'b0));
    end
    if(LOCAL_REGS) begin : boundaries
        reg [W-1:0] source,sink;
        always @(posedge clk) if(advance && !rst) begin source<=new_states;sink<=data_out[W-1:0];end
        assign to_ram=source,old_states=sink;
    end else begin
        assign to_ram=new_states,old_states=data_out[W-1:0];
    end
endmodule

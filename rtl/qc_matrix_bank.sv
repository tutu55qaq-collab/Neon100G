// One graph-coloured column bank. The two group parities give the narrow
// engine a complete cyclic window even when the lift straddles group 15/0.
module neon_qc_matrix_bank #(parameter B=0,L=256,C=16)(
    input wire clk,input wire load,input wire [$clog2(C)-1:0] load_ctx,
    input wire [6:0] pair_index,input wire [2047:0] channel_pair,
    input wire issue,input wire [$clog2(C)-1:0] ctx,input wire [4:0] layer,
    input wire [3:0] grp,input wire first,
    input wire commit,input wire [$clog2(C)-1:0] write_ctx,input wire [4:0] write_layer,
    input wire [3:0] write_grp,input wire [L*203-1:0] updates,
    output wire [7*L-1:0] operands
);
    `include "rtl/qc_matrix_geometry.svh"
    localparam W=qc_width(B),S=qc_slots(B),G=256/L;
    wire [26:0] rd=qc_desc(B,layer),wd=qc_desc(B,write_layer);
    wire [7:0] rs=rd[7:0],ws=wd[7:0];
    wire [4:0] re=rd[16:12],we=wd[16:12];
    wire [3:0] rslot=rd[11:8],wslot=wd[11:8];
    wire [$clog2(C*S)-1:0] ra=ctx*S+rslot,wa=write_ctx*S+wslot;
    reg [7:0] shift_q;reg from_channel;
    always @(posedge clk) begin shift_q<=rs;from_channel<=first && rd[25];end

    // Two natural columns enter together. Separate their write ports by
    // column parity, and pack the full lift at a single address per column.
    wire [1023:0] channel_read[0:1];
    for(genvar par=0;par<2;par=par+1) begin : initial_llr
        reg [3:0] slot;reg present;
        always @* begin
            slot=0;present=0;
            case(pair_index)
                `include "rtl/qc_load_cases.svh"
            endcase
        end
        (* ram_style="block" *) reg [1023:0] ram[0:C*S-1];reg [1023:0] q;
        always @(posedge clk) begin
            if(load && present) ram[load_ctx*S+slot]<=channel_pair[1024*par+:1024];
            if(issue && first && rd[25] && rd[17]==par) q<=ram[ra];
        end
        assign channel_read[par]=q;
    end
    reg parity_q;reg [3:0] grp_q;
    always @(posedge clk) begin parity_q<=rd[17];grp_q<=grp;end
    wire [1023:0] raw_channel=parity_q?channel_read[1]:channel_read[0];
    wire [7:0] first_z=grp_q*L+shift_q;
    wire [4*L-1:0] channel_window={raw_channel,raw_channel}>>(4*first_z);
    wire [L*W-1:0] check_order,natural;
    for(genvar i=0;i<L;i=i+1) begin
        wire [202:0] lane=updates[i*203+:203];
        wire [6:0] edge_value[0:28];
        for(genvar e=0;e<29;e=e+1) assign edge_value[e]=lane[7*e+:7];
        assign check_order[i*W+:W]=edge_value[we];
    end
    function automatic [L*W-1:0] rotate(input [L*W-1:0] value,input [$clog2(L)-1:0] shift);
        reg [L*W-1:0] tmp;
        begin
            tmp=value;
            for(integer s=0;s<$clog2(L);s=s+1)
                if(shift[s]) tmp={tmp,tmp}>>(W*(1<<s));
            rotate=tmp;
        end
    endfunction
    wire [$clog2(L)-1:0] wr_low=ws;
    wire [$clog2(L)-1:0] back=0-wr_low;
    assign natural=rotate(check_order,back);
    wire [L*W-1:0] window;
    if(G==1) begin : whole_lift
        wire [W*L-1:0] q;
        neon_qc_wide_post #(.WIDTH(W*L),.DEPTH(C*S),.ULTRA_SLICES(B<12?8:7))
            storage(clk,commit && we<29,issue && re<29,wa,ra,natural,q);
        assign window=rotate(q,shift_q);
    end else begin : staggered
        localparam GW=$clog2(G);
        wire [GW-1:0] rbase=grp+(rs/L),wbase=write_grp+(ws/L);
        wire [L*W-1:0] q[0:1];reg first_half;
        always @(posedge clk) first_half<=rbase[0];
        for(genvar half=0;half<2;half=half+1) begin : half_bank
            wire [GW-1:0] rg=rbase+(rbase[0]!=half),wg=wbase+(wbase[0]!=half);
            wire [$clog2(C*S*G/2)-1:0] raddr=ra*(G/2)+(rg>>1),waddr=wa*(G/2)+(wg>>1);
            // Per-sample write enables preserve the other part of an
            // unaligned packed word. All reads use one common bank address.
            (* ram_style="block" *) reg [L*8-1:0] ram[0:C*S*G/2-1];reg [L*8-1:0] bytes_q;
            for(genvar i=0;i<L;i=i+1) begin : sample
                wire enable=commit && we<29 && ((wbase[0]==half)==(i>=wr_low));
                always @(posedge clk) if(enable) ram[waddr][8*i+:8]<={{(8-W){1'b0}},natural[i*W+:W]};
                assign q[half][W*i+:W]=bytes_q[8*i+:W];
            end
            always @(posedge clk) if(issue && re<29) bytes_q<=ram[raddr];
        end
        wire [2*L*W-1:0] adjacent=first_half?{q[0],q[1]}:{q[1],q[0]};
        assign window=adjacent>>(W*shift_q[$clog2(L)-1:0]);
    end
    for(genvar i=0;i<L;i=i+1) begin
        wire [3:0] x=channel_window[4*i+:4];
        wire [W-1:0] p=window[W*i+:W];
        assign operands[7*i+:7]=from_channel?{{3{x[3]}},x}:{{(7-W){p[W-1]}},p};
    end
endmodule

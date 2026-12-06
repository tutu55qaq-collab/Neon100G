// Each lane receives eight consecutive positions rotated by 9*g in the
// padded 1024-bit representation. The one byte containing position 1023
// splits the scan. All other accepted bytes use the same fixed GF update.
module neon_qc267_byte_syndromes(input wire clk,rst,take,input wire [6:0] tick,
    input wire [3:0] slot,input wire [455:0] pieces,output reg valid,output reg [5:0] group_no,
    output reg [3:0] report_slot,output reg [9:0] syndrome1,syndrome3);
    `include "rtl/qc267_byte_gf.svh"
    wire [47:0] snapshots[0:56];
    for(genvar g=0;g<57;g=g+1) begin : lane
        localparam BREAK=(1023-9*g)/8;
        wire [7:0] bits=pieces[8*g+:8];
        reg [9:0] s1,s3,before1,before3;
        reg [7:0] middle;
        wire [9:0] n1=bch_byte1(tick==0 ? 10'd0:s1,bits);
        wire [9:0] n3=bch_byte3(tick==0 ? 10'd0:s3,bits);
        reg [47:0] saved;
        always @(posedge clk) if(take) begin
            if(tick==BREAK) begin before1<=s1;before3<=s3;middle<=bits;s1<=0;s3<=0;end
            else begin s1<=n1;s3<=n3;end
            if(tick==127) begin
                if(BREAK==127) saved<={s1,s3,bits,20'd0};
                else saved<={before1,before3,middle,n1,n3};
            end
        end
        assign snapshots[g]=saved;
    end
    reg serial;reg [5:0] index;reg [3:0] owner;
    always @(posedge clk) begin
        if(rst) begin serial<=0;index<=0;end
        else if(take && tick==127) begin serial<=1;index<=0;owner<=slot;end
        else if(serial) begin
            if(index==56) serial<=0;
            else index<=index+1'b1;
        end
    end
    reg [47:0] block_q;reg [39:0] factors;reg [2:0] residue;
    reg [5:0] group0,group1;reg [3:0] slot0,slot1;reg v0,v1;
    reg [9:0] pre1,pre3,end1,end3,mid1,mid3;
    always @(posedge clk) begin
        if(rst) begin v0<=0;v1<=0;valid<=0;end
        else begin v0<=serial;v1<=v0;valid<=v1;end
        block_q<=snapshots[index];factors<=bch_factors(index);residue<=index[2:0];
        group0<=index;group1<=group0;group_no<=group1;
        slot0<=owner;slot1<=slot0;report_slot<=slot1;
        pre1<=bch_mul(block_q[47:38],factors[39:30]);
        pre3<=bch_mul(block_q[37:28],factors[29:20]);
        mid1<=bch_middle1(block_q[27:20],residue);mid3<=bch_middle3(block_q[27:20],residue);
        end1<=bch_mul(block_q[19:10],factors[19:10]);
        end3<=bch_mul(block_q[9:0],factors[9:0]);
        syndrome1<=pre1^mid1^end1;syndrome3<=pre3^mid3^end3;
    end
endmodule

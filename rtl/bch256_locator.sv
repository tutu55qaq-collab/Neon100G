// Radius-two locator for extended BCH(256,239). Position 255 is overall parity.
// For S1 != 0, divide locations by S1. The roots solve z^2 + z = 1 + S3/S1^3.
module neon_bch256_locator(
    input wire clk,rst,in_valid, input wire [7:0] s1,s3, input wire odd,
    output reg out_valid, output reg [1:0] status, output reg [7:0] first,second
);
    // Status 0 invalid, 1 clean, 2 one correction, 3 two corrections.
    (* rom_style="distributed" *) reg [15:0] logs[0:255];
    (* rom_style="distributed" *) reg [16:0] roots[0:255];
    initial begin
        $readmemh("rtl/bch256_log.mem",logs);
        $readmemh("rtl/bch256_roots.mem",roots);
    end
    function automatic [7:0] subtract_log(input [7:0] a,b);
        reg [8:0] diff;
        begin diff={1'b0,a}-{1'b0,b}; subtract_log=diff[7:0]-diff[8]; end
    endfunction
    function automatic [7:0] add_log(input [7:0] a,b);
        reg [8:0] sum;
        begin sum={1'b0,a}+{1'b0,b}; add_log=sum>=255 ? sum-255 : sum; end
    endfunction

    reg [15:0] l1;
    reg [7:0] l3;
    reg [2:0] flags1,flags2,flags3;
    reg [7:0] ratio,base2,base3;
    reg [16:0] pair;
    reg special3;
    reg [2:0] valid_pipe;
    always @(posedge clk) begin
        l1<=logs[s1]; l3<=logs[s3];
        flags1<={s1==0,s3==0,odd};
        ratio<=flags1[1] ? 8'd255 : subtract_log(l3,l1[15:8]);
        base2<=l1[7:0]; flags2<=flags1;
        pair<=roots[ratio]; special3<=ratio==0; base3<=base2; flags3<=flags2;
        first<=0; second<=0; status<=0;
        if(flags3[2]) begin
            if(flags3[1]) begin
                status<=flags3[0] ? 2 : 1;
                first<=flags3[0] ? 255 : 0;
            end
        end else if(special3) begin
            first<=base3; second<=flags3[0] ? 0 : 255;
            status<=flags3[0] ? 2 : 3;
        end else if(!flags3[0] && pair[16]) begin
            first<=add_log(base3,pair[15:8]); second<=add_log(base3,pair[7:0]); status<=3;
        end
        if(rst) begin valid_pipe<=0; out_valid<=0; end
        else begin valid_pipe<={valid_pipe[1:0],in_valid}; out_valid<=valid_pipe[2]; end
    end
endmodule

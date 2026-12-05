`timescale 1ns/1ps
module tb_bch256_chase_pair;
    reg clk=0,rst=1,iv=0,odd=0;
    always #1.6 clk=~clk;
    reg [15:0] base=0,delta=0;
    wire ov; wire [1:0] bk,tk; wire [15:0] br,tr;
    neon_bch256_chase_pair dut(clk,rst,iv,odd,base,delta,ov,bk,tk,br,tr);
    reg [17:0] gold[0:131071];
    reg [15:0] tags[0:255];
    reg [16:0] bq[0:4],tq[0:4];
    reg [4:0] vq=0;
    integer sent=0,received=0,gaps=0;
    task automatic check(input [16:0] s,input [1:0] kind,input [15:0] roots);
        reg [17:0] v;
        begin
            v=gold[s];
            if(kind!==v[17:16] || (kind==2 && roots[15:8]!==v[15:8]) ||
               (kind==3 && roots!==v[15:0] && {roots[7:0],roots[15:8]}!==v[15:0]))
                $fatal(1,"Parity split s=%h kind=%d roots=%h expected=%h",s,kind,roots,v);
        end
    endtask
    initial begin
        $readmemh("syndromes.mem",gold); $readmemh("tags.mem",tags);
        repeat(3) @(negedge clk);
        while(received<131072) begin
            @(negedge clk); rst=0; iv=sent<131072;
            if(iv && (sent%1009==700) && gaps==0) begin iv=0; gaps=1; end else gaps=0;
            base=sent[15:0]; odd=sent[16]; delta=tags[(sent>>8)&255];
            @(posedge clk); #0.1;
            for(integer k=4;k>0;k=k-1) begin bq[k]=bq[k-1]; tq[k]=tq[k-1]; end
            bq[0]={odd,base}; tq[0]={~odd,base^delta}; vq={vq[3:0],iv};
            if(ov!==vq[4]) $fatal(1,"Pair valid mismatch");
            if(iv) sent+=1;
            if(ov) begin check(bq[4],bk,br); check(tq[4],tk,tr); received+=1; end
        end
        $display("NEON_CHASE_PAIR_PASS pairs=%0d outputs=%0d",received,2*received); $finish;
    end
endmodule

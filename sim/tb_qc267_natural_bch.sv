`timescale 1ns/1ps
module tb_qc267_natural_bch;
    reg clk=0,rst=1,iv=0,ready=0;always #1.6 clk=!clk;
    wire ir,ov;wire [455:0] bits;wire [6:0] t;wire [3:0] slot;
    reg [511:0] input_data;
    neon_qc267_natural_bch dut(clk,rst,iv,input_data,ir,ov,ready,bits,t,slot);
    reg [511:0] words[0:35*114-1];reg [455:0] reference[0:35*128-1];
    reg [31:0] noise=32'h35a267;reg was_held=0;reg [466:0] last_data;
    integer offered=0,received=0,held=0,idle=0,ticks=0;
    initial begin
        $readmemh("natural.hex",words);$readmemh("striped.hex",reference);
        repeat(5) @(negedge clk);rst=0;
        while(received!=35*128) begin
            noise={noise[30:0],noise[31]^noise[21]^noise[1]^noise[0]};
            iv=offered<35*114 && noise[3:0]!=0;
            input_data=offered<35*114 ? words[offered] : 0;
            ready=noise[7:4]!=0 && !(ticks>=2400 && ticks<2513);
            @(posedge clk);
            if(was_held && (!ov || {slot,t,bits}!==last_data)) $fatal(1,"output changed while held");
            was_held=ov && !ready;
            if(was_held) begin held+=1;last_data={slot,t,bits};end
            if(iv && ir) offered+=1;
            if(!iv && offered<35*114) idle+=1;
            if(ov && ready) begin
                if(slot!==((received/128)%16) || t!==(received%128) || bits!==reference[received])
                    $fatal(1,"natural mapping mismatch beat=%0d word=%0d tick=%0d diff=%h",received,slot,t,bits^reference[received]);
                received+=1;
            end
            ticks+=1;if(ticks>40000) $fatal(1,"deadlock");
            @(negedge clk);
        end
        if(offered!=35*114 || !held || !idle) $fatal(1,"missing coverage");
        $display("QC267_NATURAL_PASS words=35 bytes=%0d held=%0d idle=%0d",received*57,held,idle);
        $finish;
    end
endmodule

`timescale 1ns/1ps
module tb_syndrome_span #(parameter PIPE=0);
    reg clk=0,rst=1,start=0,iv=0;reg [16:0] rs,cs;
    reg [7:0] lookup;wire ready,done,accepted;wire [7:0] mask;wire [63:0] locations;
    if(PIPE) begin
        neon_syndrome_span_pipe #(.LOCAL_VERIFY(PIPE==2)) dut(clk,rst,start,iv,rs,cs,ready,done,accepted,lookup,mask,locations);
    end else begin
        neon_syndrome_span dut(clk,rst,start,iv,rs,cs,ready,done,accepted,lookup,mask,locations);
    end
    always #1.6 clk=~clk;
    integer f,expected,total=0,positive=0,negative=0,guard;reg [255:0] patches[0:255],decoded;
    initial begin
        f=$fopen("span.txt","r");if(!f) $fatal(1,"No spans");repeat(3) @(negedge clk);rst=0;
        while($fscanf(f,"%d\n",expected)==1) begin
            start=1;@(negedge clk);start=0;
            for(integer i=0;i<256;i=i+1) begin
                if(!ready || $fscanf(f,"%h %h %h\n",rs,cs,patches[i])!=3) $fatal(1,"Missing span row");
                iv=1;@(negedge clk);
            end
            iv=0;guard=0;
            while(!done && guard<900) begin @(negedge clk);guard+=1;end
            if(!done || accepted!==expected[0]) $fatal(1,"Span validity %d",total);
            for(integer r=0;r<256;r=r+1) begin
                lookup=r;#0.1;decoded=0;
                for(integer k=0;k<8;k=k+1) if(mask[k]) decoded[locations[8*k+:8]]=1;
                if(decoded!==patches[r]) $fatal(1,"Wrong patch word=%d row=%d",total,r);
            end
            @(negedge clk);
            total+=1;if(expected) positive+=1;else negative+=1;
        end
        $display("NEON_SPAN_PASS words=%0d accepted=%0d rejected=%0d",total,positive,negative);$finish;
    end
endmodule
module tb_syndrome_span_pipe;tb_syndrome_span #(.PIPE(1)) test();endmodule
module tb_syndrome_span_local;tb_syndrome_span #(.PIPE(2)) test();endmodule

`timescale 1ns/1ps
module tb_qc267_verdict_parts;
    `include "sim/verdict_parameters.svh"
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg [6:0] phase=0;reg [3:0] visit_index=0;reg [1007:0] history=0;
    reg [65535:0] natural[0:2],tmp;
    wire [2:0] v0,v1,iq0,iq1,oq0,oq1;wire [47:0] t0,t1;
    wire [5:0] g0,g1;wire [3068:0] h0,h1;
    verdict_reference #(.SNAP(SNAP)
`ifdef QC267_VERDICT_GROUPS
        ,.GROUPS(GROUPS)
`endif
    ) golden(clk,rst,phase,visit_index,history,natural[0],natural[1],natural[2],
        iq0,oq0,v0,t0,g0,h0);
    neon_qc267_verdict physical(clk,rst,phase,visit_index,history,natural[0],natural[1],natural[2],
        iq1,oq1,v1,t1,g1,h1);
    integer fd,epoch=0,ticks=0,groups=0,verdicts=0;
    reg [62:0] token;reg [3:0] due;
    always @(posedge clk) begin
        if(rst) begin phase<=0;visit_index<=0;history<=0;end
        else begin
            if(phase==0) begin
                token=0;token[2:0]=1+epoch%7;
                for(integer j=0;j<3;j=j+1) begin
                    token[6+16*j+:16]=3*epoch+j;token[54+3*j+:3]=1+(epoch+j)%7;
                end
                history[63*visit_index+:63]<=token;epoch+=1;
            end
            if(phase==83) begin phase<=0;visit_index<=visit_index+1'b1;end else phase<=phase+1'b1;
            if(phase==SNAP%84) for(integer j=0;j<3;j=j+1) begin
                if($fscanf(fd,"%h\n",tmp)!=1) $fatal(1,"missing hard word");
                natural[j]<=tmp;
            end
        end
    end
    initial begin
        fd=$fopen("hard.hex","r");if(!fd) $fatal(1,"missing verdict fixture");
        natural[0]=0;natural[1]=0;natural[2]=0;
        repeat(3) @(negedge clk);rst=0;
        repeat(84*38) begin
            @(negedge clk);
            if({v0,t0,g0,h0,iq0,oq0}!=={v1,t1,g1,h1,iq1,oq1})
                $fatal(1,"partition verdict differs tick=%0d phase=%0d",ticks,phase);
            if(ticks>84*12) begin
                for(integer j=0;j<3;j=j+1) if(v1[j]) begin
                    if((^h1[1023*j+:1023])===1'bx) $fatal(1,"unknown hard word");
                    groups+=1;
                end
                if(phase==79) begin
                    due=visit_index-(GROUPS-1);
                    for(integer j=0;j<3;j=j+1) if(history[63*due+j]) begin
                        if((^{iq1[j],oq1[j]})===1'bx) $fatal(1,"unknown live stop slot");
                        verdicts+=1;
                    end
                end
            end
            ticks+=1;
        end
        if(groups<1000 || verdicts<24) $fatal(1,"short verdict test");
        $display("QC267_VERDICT_PASS ticks=%0d groups=%0d verdicts=%0d",ticks,groups,verdicts);$finish;
    end
endmodule

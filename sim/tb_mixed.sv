`timescale 1ns/1ps
module tb_mixed;
    reg clk=0,rst=1,valid=0;
    always #1.6 clk=~clk;
    reg [767:0] samples=0;
    reg [1535:0] cr[0:3],ci[0:3];
    reg [335:0] hr[0:3],hi[0:3];
    integer c=0;
    wire v12,v14,vt;
    wire [511:0] d12,d14,td;
    neon_fde12_group f12(clk,rst,valid,samples,cr[c],ci[c],v12,d12);
    neon_fde14_group f14(clk,rst,valid,samples,cr[c],ci[c],v14,d14);
    neon_td7_hard_group fir(clk,rst,valid,samples,hr[c],hi[c],vt,td);
    reg [511:0] g12[0:1023],g14[0:1023],gt[0:1023];
    reg [511:0] e12,e14,et;
    reg [767:0] data;
    reg [38:0] history=0;
    integer coef,file,fields,n=0,g=0,t=0,rs,vs,idx;
    initial begin
        repeat(36) @(negedge clk);
        coef=$fopen("coefficients.txt","r"); file=$fopen("mixed_vectors.txt","r");
        if (!coef || !file) $fatal(1,"Missing independent vectors");
        for(integer j=0;j<4;j=j+1)
            if($fscanf(coef,"%h %h %h %h",cr[j],ci[j],hr[j],hi[j])!=4) $fatal(1,"Coefficient row");
        while(!$feof(file)) begin
            fields=$fscanf(file,"%d %d %d %h %h %h %h",rs,vs,idx,data,et,e12,e14);
            if(fields==7) begin
                @(negedge clk); rst=rs; valid=vs; c=idx; samples=data;
                if(rst && (n!=g || n!=t)) $fatal(1,"Coefficient epoch was not drained");
                if(valid) begin gt[n]=et; g12[n]=e12; g14[n]=e14; n=n+1; end
                @(posedge clk); #0.1;
                history=rst?0:{history[37:0],valid};
                if(vt!==history[10] || v12!==history[38] || v14!==history[38]) $fatal(1,"Valid latency");
                if(vt) begin
                    if(td!==gt[t]) $fatal(1,"Hard TD word %0d: %h != %h",t,td,gt[t]);
                    t=t+1;
                end
                if(v12) begin
                    if(d12!==g12[g] || d14!==g14[g]) $fatal(1,"FDE block %0d: %h != %h / %h != %h",g,d12,g12[g],d14,g14[g]);
                    g=g+1;
                end
            end else if(!$feof(file)) $fatal(1,"Malformed data file");
        end
        if(n==0 || n!=t || n!=g) $fatal(1,"Output count");
        $display("NEON_MIXED_PASS blocks=%0d",n);
        $finish;
    end
endmodule

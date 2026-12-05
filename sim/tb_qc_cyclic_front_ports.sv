`timescale 1ns/1ps
module tb_qc_cyclic_front_ports;
    reg clk=0,run=0;always #1.6 clk=~clk;
    reg [6:0] phase=0;reg [10:0] cursor=0;reg [863:0] data=0;
    wire [863:0] result;reg [863:0] wanted;reg [11:0] valid;
    neon_qc_cyclic_front dut(clk,1'b1,1'b0,5'd0,1792'd0,,1'b0,,,,
                            run,phase,cursor,data,result);
    integer f,fields,bits=0;
    initial begin
        f=$fopen("ports.hex","r");if(!f) $fatal(1,"missing posterior samples");
        #140;@(negedge clk);
        for(integer t=-3;t<4096;t=t+1) begin
            phase=(t+3)%84;cursor=t+3;run=t>=0;
            if(run) begin
                fields=$fscanf(f,"%h %h %h\n",data,valid,wanted);
                if(fields!=3) $fatal(1,"short input");
            end
            @(posedge clk);#0.3;
            if(run) for(integer k=0;k<12;k=k+1) if(valid[k]) begin
                if(result[72*k+:72]!==wanted[72*k+:72])
                    $fatal(1,"wrong shared word sample clock=%0d bank=%0d",t,k);
                bits+=72;
            end
            @(negedge clk);
        end
        $display("NEON_CYCLIC_FRONT_PORT_PASS bits=%0d",bits);$finish;
    end
endmodule

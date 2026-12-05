`timescale 1ns/1ps
module tb_qc_fixed_state #(parameter LOCAL_REGS=0);
    localparam W=10336;
    reg clk=0,rst=1,advance=0;always #1.6 clk=~clk;
    reg [W-1:0] written=0,previous;
    wire [W-1:0] returned;
    reg [W-1:0] history[0:511];
    neon_qc_fixed_state #(.LOCAL_REGS(LOCAL_REGS)) dut(clk,rst,advance,written,returned);
    integer compared=0,paused=0;
    initial begin
        #140;
        for(integer epoch=0;epoch<2;epoch=epoch+1) begin
            @(negedge clk);rst=1;advance=0;
            @(negedge clk);rst=0;
            for(integer t=0;t<1130;t=t+1) begin
                if(t%79==33) begin
                    advance=0;previous=returned;
                    repeat(3) begin
                        @(posedge clk);#0.4;
                        if(t>=356 && returned!==previous) $fatal(1,"state moved during pause");
                        paused=paused+1;@(negedge clk);
                    end
                end
                advance=1;
                for(integer k=0;k<W/32;k=k+1) written[k*32+:32]=$urandom;
                history[t%512]=written;
                @(posedge clk);#0.4;
                if(t>=356) begin
                    if(returned!==history[(t-356)%512]) $fatal(1,"state mismatch at epoch %0d clock %0d",epoch,t);
                    compared=compared+W;
                end
                @(negedge clk);
            end
        end
        $display("NEON_FIXED_STATE_PASS bits=%0d pauses=%0d",compared,paused);$finish;
    end
endmodule

module tb_qc_registered_state;
    tb_qc_fixed_state #(.LOCAL_REGS(1)) test();
endmodule

`timescale 1ns/1ps
module tb_spatial_chase #(parameter WEAK=3);
    reg clk=0,rst=1,iv=0; reg [1023:0] llr; reg [7:0] tie_start; reg [1:0] iter;
    wire ov; wire [255:0] hard; wire [1023:0] ext;
    neon_spatial_chase #(.WEAK(WEAK)) dut(clk,rst,iv,llr,tie_start,iter,ov,hard,ext);
    always #1.6 clk=~clk;
    reg [255:0] gh[0:383]; reg [1023:0] ge[0:383];
    reg [255:0] row_h; reg [1023:0] row_e;
    integer f,taper,actual,got=0,sent=0,pending=0,run_len=0,longest=0,ticks=0;
    task automatic accept_output;
        begin
            @(posedge clk); #0.1;
            if(ov) begin
                if(got>=sent || hard!==gh[got] || ext!==ge[got]) $fatal(1,"Spatial W=%d result %d",WEAK,got);
                got+=1;
            end
            ticks+=1;
            if(ticks>500) $fatal(1,"Spatial timeout");
        end
    endtask
    initial begin
        f=$fopen("soft-components.txt","r"); if(!f) $fatal(1,"Missing vectors");
        repeat(4) @(negedge clk);rst=0;
        while($fscanf(f,"%d %d %d %h %h %h\n",tie_start,iter,taper,llr,row_h,row_e)==6) begin
            actual=taper && iter>=2?(iter==2?5:3):6;
            if(actual==WEAK) begin
                gh[sent]=row_h;ge[sent]=row_e;sent+=1;iv=1;
                run_len+=1; if(run_len>longest) longest=run_len;
                accept_output();@(negedge clk);
                if(sent%29==0) begin iv=0;run_len=0;accept_output();@(negedge clk);end
            end
        end
        iv=0;
        while(got<sent) begin accept_output();@(negedge clk);end
        if(sent<48 || longest<29) $fatal(1,"Insufficient continuous traffic");
        $display("NEON_SPATIAL_PASS weak=%0d components=%0d checked_llrs=%0d max_consecutive=%0d",WEAK,got,256*got,longest);$finish;
    end
endmodule
module tb_spatial_3; tb_spatial_chase #(.WEAK(3)) test(); endmodule
module tb_spatial_5; tb_spatial_chase #(.WEAK(5)) test(); endmodule
module tb_spatial_6; tb_spatial_chase #(.WEAK(6)) test(); endmodule

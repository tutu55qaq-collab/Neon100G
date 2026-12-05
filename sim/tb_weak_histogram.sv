`timescale 1ns/1ps
module tb_weak_histogram;
    localparam COUNT=2560,DELAY=14;
    reg clk=0;
    reg [1023:0] llr;
    reg [7:0] tie_start;
    wire [77:0] ordered;
    neon_weak_histogram dut(clk,llr,tie_start,ordered);
    always #1.6 clk=~clk;
    reg [77:0] gold[0:COUNT-1];
    reg [31:0] random_state=32'hcd519a35;
    integer mag,index,found,checked=0;
    initial begin
        for(integer t=0;t<COUNT+DELAY-1;t=t+1) begin
            @(negedge clk);
            if(t<COUNT) begin
                tie_start=t[7:0];
                for(integer i=0;i<256;i=i+1) begin
                    random_state=random_state^(random_state<<13);
                    random_state=random_state^(random_state>>17);
                    random_state=random_state^(random_state<<5);
                    if(t<2048) mag=t>>8;
                    else if(t<2304) mag=random_state[2:0];
                    else mag=((i-tie_start)&255)%43==0?random_state[0]:7;
                    llr[4*i+:4]=random_state[9]?-mag:mag;
                end
                found=0;gold[t]=0;
                for(integer m=0;m<8;m=m+1) for(integer j=0;j<256;j=j+1) if(found<6) begin
                    index=(j+tie_start)&255;
                    mag=$signed(llr[4*index+:4]);if(mag<0) mag=-mag;
                    if(mag==m) begin
                        gold[t][13*found+:13]={1'b0,m[2:0],index<tie_start,index[7:0]};found+=1;
                    end
                end
                if(found!=6) $fatal(1,"Missing weak position");
            end
            @(posedge clk);#0.1;
            if(t>=DELAY-1) begin
                if(ordered!==gold[checked]) $fatal(1,"Weak position mismatch %d %h %h",checked,ordered,gold[checked]);
                checked+=1;
            end
        end
        $display("NEON_WEAK_HIST_PASS components=%0d ordered_positions=%0d all_tie_rotations=%0d",checked,6*checked,2048);
        $finish;
    end
endmodule

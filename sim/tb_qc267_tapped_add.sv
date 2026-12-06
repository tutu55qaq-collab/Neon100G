`timescale 1ns/1ps
module tb_qc267_tapped_add;
    reg [6:0] value;reg [2:0] first,second;reg select_second,subtract,active;
    wire [5:0] q6;wire [6:0] q7;
    neon_qc267_tapped_add #(.W(6)) small_sum(value[5:0],first,second,select_second,subtract,active,q6);
    neon_qc267_tapped_add #(.W(7)) full_sum(value,first,second,select_second,subtract,active,q7);
    integer expected,n=0,m;
    initial begin
        for(integer k=0;k<65536;k=k+1) begin
            {value,first,second,select_second,subtract,active}=k[15:0];
            m=active ? (select_second ? second : first) : 0;
            expected=subtract ? value-m : value+m;
            #1;
            if(q6!==expected[5:0] || q7!==expected[6:0]) $fatal(1,"signed update mismatch at %h",k);
            n+=1;
        end
        $display("QC267_TAPPED_PASS combinations=%0d signed_updates=%0d",n,2*n);$finish;
    end
endmodule

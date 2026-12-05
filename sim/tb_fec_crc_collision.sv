`timescale 1ns/1ps
module tb_fec_crc_collision #(parameter FULL=1);
    tb_fec_payload #(.FULL(FULL)) test();
    wire final_row,replayed,word_ok;
    wire [2:0] iterations;
    if(FULL==2) begin
        assign {final_row,replayed,word_ok,iterations}={
            test.row_fire && test.integrated_paired.receiver.last_row,test.integrated_paired.receiver.replayed,
            test.integrated_paired.receiver.word_ok,test.integrated_paired.receiver.iterations};
    end else begin
        assign {final_row,replayed,word_ok,iterations}={
            test.row_fire && test.integrated.receiver.last_row,test.integrated.receiver.replayed,
            test.integrated.receiver.word_ok,test.integrated.receiver.iterations};
    end
    integer capture;
    initial begin
        capture=$fopen("collision-port.txt","w");
        if (!capture) $fatal(1,"Cannot open application capture");
    end
    always @(posedge test.clk) if (!test.rst) begin
        if (final_row) $fdisplay(capture,"W %0d %0d %0d %0d",test.id,iterations,replayed,word_ok);
        if (test.dv)
            $fdisplay(capture,"D %0d %b%b%b",test.id,test.crc,test.seq,test.fec);
        if (test.ov && test.ord)
            $fdisplay(capture,"P %0d %b %016h %0128h",test.id,test.ol,test.keep,test.data);
    end
endmodule
module tb_fec_paired_crc_collision;
    tb_fec_crc_collision #(.FULL(2)) test();
endmodule

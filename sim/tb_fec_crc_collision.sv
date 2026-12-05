`timescale 1ns/1ps
module tb_fec_crc_collision;
    tb_fec_payload #(.FULL(1)) test();
    integer capture;
    initial begin
        capture=$fopen("collision-port.txt","w");
        if (!capture) $fatal(1,"Cannot open application capture");
    end
    always @(posedge test.clk) if (!test.rst) begin
        if (test.integrated.receiver.valid_row && test.integrated.receiver.row_ready &&
            test.integrated.receiver.last_row)
            $fdisplay(capture,"W %0d %0d %0d %0d",test.id,test.integrated.receiver.iterations,
                      test.integrated.receiver.replayed,test.integrated.receiver.word_ok);
        if (test.dv)
            $fdisplay(capture,"D %0d %b%b%b",test.id,test.crc,test.seq,test.fec);
        if (test.ov && test.ord)
            $fdisplay(capture,"P %0d %b %016h %0128h",test.id,test.ol,test.keep,test.data);
    end
endmodule

`timescale 1ns/1ps
module tb_fec_full_superframe;
    tb_fec_payload #(.FULL(2),.SUPERFRAME(1)) test();
    integer words=0,four_rounds=0;
    wire word_taken=test.integrated_paired.receiver.valid_row && test.integrated_paired.receiver.row_ready &&
                    test.integrated_paired.receiver.last_row;
    always @(posedge test.clk) if(!test.rst && word_taken) begin
        if(test.integrated_paired.receiver.word_ok!==1'b1) $fatal(1,"Unexpected invalid word %0d",words);
        if(words==0 || words==253) begin
            if(test.integrated_paired.receiver.iterations!==3'd4 || !test.integrated_paired.receiver.replayed)
                $fatal(1,"Expected full search and rectangle repair for word %0d",words);
            four_rounds+=1;
        end else if(test.integrated_paired.receiver.iterations!==0)
            $fatal(1,"Unexpected iteration on clean word %0d",words);
        words+=1;
        if(words==255) $display("NEON_FULL_SUPERFRAME words=%0d four_rounds=%0d",words,four_rounds);
    end
endmodule

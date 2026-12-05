`timescale 1ns/1ps
module tb_fec_varied_windows;
    tb_fec_payload #(.FULL(2)) test();
    integer checks, group_no, wanted_valid, wanted_iterations, rows=0, words=0;
    initial begin
        checks=$fopen("word-checks.txt","r");
        if(!checks) $fatal(1,"Missing varied AWGN word verdicts");
    end
    always @(posedge test.clk) begin
        if(test.rst) rows<=0;
        else if(test.row_fire) begin
            if(rows%256>=16 && rows%256<255 &&
               test.integrated_paired.receiver.hard[254:16]!==test.hard_rows[rows][254:16])
                $fatal(1,"AWGN group %0d disagrees on decoded information row %0d",test.id,rows);
            if(test.integrated_paired.receiver.word_ok!==test.row_ok[rows])
                $fatal(1,"AWGN group %0d row %0d has the wrong FEC status",test.id,rows);
            if(rows%256==255) begin
                if($fscanf(checks,"%d %d %d\n",group_no,wanted_valid,wanted_iterations)!=3 || group_no!=test.id)
                    $fatal(1,"Missing independent word result");
                if(test.integrated_paired.receiver.iterations!==wanted_iterations[2:0] ||
                   test.integrated_paired.receiver.word_ok!==wanted_valid[0])
                    $fatal(1,"AWGN group %0d word %0d has the wrong decode path",test.id,rows/256);
                words=words+1;
                $display("NEON_VARIED_WORD group=%0d cumulative=%0d valid=%0d iterations=%0d",
                         test.id,words,wanted_valid,wanted_iterations);
            end
            rows<=rows+1;
        end
    end
endmodule

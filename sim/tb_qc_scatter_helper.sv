`timescale 1ns/1ps
module tb_qc_scatter_helper #(parameter FOLD=0);
    reg clk=0,rst=1,load=0,release_word=0;always #1.6 clk=~clk;
    reg [1:0] load_ctx=0,emit_ctx=0;reg [6:0] pair_index=0;reg [5:0] constituent=0;
    reg [2047:0] samples;wire vacant,done;wire [2:0] passes;
    wire [1022:0] hard;wire [15:0] remaining;
    neon_qc_matrix_engine #(.L(16),.C(4),.LINK_BANKS(1),.OUTER_EARLY(1),.POSTERIOR_CAP(31),.COMPACT(1),.SCATTER_CHANNEL(1),.FOLD_HARD(FOLD))
        dut(clk,rst,1'b1,load,load_ctx,pair_index,samples,vacant,emit_ctx,constituent,release_word,done,passes,hard,1'b1,remaining);
    integer sd,hd,config_fd,words,want_pass;reg [1022:0] want_hard;
    initial begin
        sd=$fopen("input.hex","r");hd=$fopen("outer.hex","r");
        config_fd=$fopen("word-count.txt","r");
        if($fscanf(config_fd,"%d",words)!=1 || (words!=2 && words!=6)) $fatal(1,"word count");
        repeat(4) @(negedge clk);rst=0;
        fork
            for(integer w=0;w<words;w=w+1) begin
                load_ctx=w;#0.1;while(!vacant) @(negedge clk);
                for(integer p=0;p<128;p=p+1) begin
                    load=1;pair_index=p;
                    if($fscanf(sd,"%h\n",samples)!=1) $fatal(1,"truncated receiver input");
                    @(negedge clk);
                end
                load=0;
            end
            for(integer w=0;w<words;w=w+1) begin
                emit_ctx=w;#0.1;while(!done) @(negedge clk);
                if($fscanf(hd,"%d\n",want_pass)!=1 || passes!==want_pass[2:0]) $fatal(1,"stopping pass");
                for(integer k=0;k<57;k=k+1) begin
                    constituent=k;#0.1;
                    if($fscanf(hd,"%h\n",want_hard)!=1 || hard!==want_hard) $fatal(1,"word %d BCH group %d",w,k);
                    if(words==6 && (k==14 || k==39)) begin
                        repeat(11) @(negedge clk);
                        if(!done || hard!==want_hard) $fatal(1,"output changed while held");
                    end
                    release_word=(k==56);@(negedge clk);
                end
                release_word=0;
            end
        join
        if(remaining!==0) $fatal(1,"outstanding lifted checks");
        $display("NEON_SCATTER_HELPER_PASS words=%0d llrs=%0d hard_bits=%0d",words,words*65536,words*58112);$finish;
    end
    initial begin repeat(90000) @(posedge clk);$fatal(1,"helper watchdog");end
endmodule

module tb_qc_scatter_folded;
    tb_qc_scatter_helper #(.FOLD(1)) test();
endmodule

module tb_qc_scatter_scanned;
    tb_qc_scatter_helper #(.FOLD(2)) test();
endmodule

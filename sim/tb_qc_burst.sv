`timescale 1ns/1ps
module tb_qc_burst #(parameter REGISTER_CHECK=0,PIPE_BANKS=0,REGISTER_RECORDS=0,REGISTER_HARD=0);
    localparam WORDS=9,N=65536,K=56972,FRAMES=18,APP=3524;
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg iv=0;reg [4:0] chunks;reg [1791:0] llrs;
    wire ir,ov,last,decision,crc,seq,fec;wire [511:0] payload;wire [63:0] keep;
    neon_qc_burst_receiver #(.REGISTER_CHECK(REGISTER_CHECK),.PIPE_BANKS(PIPE_BANKS),.REGISTER_RECORDS(REGISTER_RECORDS),.REGISTER_HARD(REGISTER_HARD)) dut(clk,rst,64'h100000000,iv,chunks,llrs,ir,ov,1'b1,
                               payload,keep,last,decision,crc,seq,fec);
    reg [3:0] samples[0:WORDS*N-1];reg expected[0:WORDS*K-1];reg [7:0] app[0:FRAMES*APP-1];
    integer sent=0,internal_sent=0,issues=0,ticks=0,stalls=0,bits=0,words=0,frames=0,lasts=0,bytes=0,j;
    integer proposed,ingress_active=0,normal_beats=0,catchup_beats=0;
    initial begin
        $readmemh("burst-llr.mem",samples);$readmemh("burst-info.mem",expected);$readmemh("burst-app.mem",app);
        repeat(5) @(negedge clk);rst=0;
        while(bits<WORDS*K || lasts<FRAMES) begin
            if(!iv && sent<WORDS*N) begin
                proposed=issues%11<=2?28:25;
                if((WORDS*N-sent)/16<proposed) proposed=(WORDS*N-sent)/16;
                chunks=proposed;llrs=0;
                for(j=0;j<16*proposed;j=j+1) llrs[4*j+:4]=samples[sent+j];
                iv=1;
            end
            @(posedge clk);
            if(iv) ingress_active+=1;
            if(iv && !ir) stalls+=1;
            if(dut.scalar_valid && dut.scalar_ready) begin
                if(dut.chunk[3:0]!==samples[internal_sent]) $fatal(1,"Rate FIFO order %0d",internal_sent);
                internal_sent+=1;
            end
            if(dut.receiver.hv && dut.receiver.hr && dut.receiver.hl) begin
                if(dut.receiver.iterations!==3'd6) $fatal(1,"Short QC iteration mix at word %d",words);
                words+=1;
            end
            if(dut.receiver.iv && dut.receiver.ir) begin
                if(dut.receiver.ib!==expected[bits] || dut.receiver.word_ok!==1'b1) $fatal(1,"QC information %d",bits);
                bits+=1;
            end
            if(decision) begin if({crc,seq,fec}!==3'b111) $fatal(1,"QC frame %d",frames);frames+=1;end
            if(ov) begin
                for(j=0;j<64;j=j+1) if(keep[j]) begin
                    if(payload[8*j+:8]!==app[bytes]) $fatal(1,"Application byte %d",bytes);
                    bytes+=1;
                end
                if(last) lasts+=1;
            end
            if(iv && ir) begin
                sent+=16*chunks;issues+=1;normal_beats+=chunks==25;catchup_beats+=chunks==28;
                #0.1;iv=0;
            end else #0.1;
            ticks+=1;
            if(ticks>3500000) $fatal(1,"QC burst watchdog %d %d %d %d",sent,bits,frames,lasts);
            @(negedge clk);
        end
        if(sent!=WORDS*N || internal_sent!=sent || words!=WORDS || bytes!=FRAMES*APP || frames!=FRAMES ||
           stalls==0 || normal_beats==0 || catchup_beats==0) $fatal(1,"QC burst count mismatch");
        $display("NEON_QC_BURST_PASS ticks=%0d llrs=%0d info=%0d words=%0d frames=%0d bytes=%0d input_stalls=%0d source_cycles=%0d normal=%0d catchup=%0d",
                 ticks,sent,bits,words,frames,bytes,stalls,ingress_active,normal_beats,catchup_beats);
        $finish;
    end
endmodule

module tb_qc_burst_registered;
    tb_qc_burst #(.REGISTER_CHECK(1)) check();
endmodule

module tb_qc_burst_banked;
    tb_qc_burst #(.REGISTER_CHECK(1),.PIPE_BANKS(1)) test();
endmodule

module tb_qc_burst_record_register;
    tb_qc_burst #(.REGISTER_CHECK(1),.PIPE_BANKS(1),.REGISTER_RECORDS(1)) test();
endmodule
module tb_qc_burst_hard_register;
    tb_qc_burst #(.REGISTER_CHECK(1),.PIPE_BANKS(1),.REGISTER_RECORDS(1),.REGISTER_HARD(1)) test();
endmodule

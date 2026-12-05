`timescale 1ns/1ps
module tb_qc_receiver #(parameter WORDS=3,SCENARIOS=2,SEVEN_PASSES=0);
    localparam N=65536,K=56972,FRAMES=WORDS*K/(3536*8),APP=3524;
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg [3:0] samples[0:SCENARIOS*WORDS*N-1];reg expected_info[0:SCENARIOS*WORDS*K-1];
    reg [3:0] word_status[0:SCENARIOS*WORDS-1];reg [2:0] flags[0:SCENARIOS*FRAMES-1];
    reg [7:0] application[0:SCENARIOS*FRAMES*APP-1];
    integer scenario,sent,received_info,inner_done,outer_done,frames,bytes,lasts,accepts,ticks,stalls,blocked;
    wire iv=sent<WORDS*N;
    wire ir,ov,last,decision,crc,seq,fec;
    wire ready=scenario==0 || ticks%19>3;
    wire [511:0] payload;wire [63:0] keep;
    neon_qc_payload_receiver #(.SEVEN_PASSES(SEVEN_PASSES)) dut(clk,rst,64'h0000000100000000,iv,
        samples[scenario*WORDS*N+sent],ir,ov,ready,payload,keep,last,decision,crc,seq,fec);
    task automatic exercise;
        integer lane;
        begin
            rst=1;sent=0;received_info=0;inner_done=0;outer_done=0;frames=0;bytes=0;
            lasts=0;accepts=0;ticks=0;stalls=0;blocked=0;
            repeat(5) @(negedge clk);rst=0;
            while(received_info<WORDS*K || frames<FRAMES || lasts<accepts) begin
                @(posedge clk);
                if(iv && !ir) stalls+=1;
                if(ov && !ready) blocked+=1;
                if(dut.hv && dut.hr && dut.hl) begin
                    if(dut.iterations!==word_status[scenario*WORDS+inner_done][2:0])
                        $fatal(1,"QC iteration mismatch case %d word %d got %d",scenario,inner_done,dut.iterations);
                    inner_done+=1;
                end
                if(dut.iv && dut.ir) begin
                    if(dut.ib!==expected_info[scenario*WORDS*K+received_info] ||
                       dut.word_ok!==word_status[scenario*WORDS+outer_done][3] ||
                       dut.il!==(received_info%K==K-1))
                        $fatal(1,"Outer information mismatch case %d bit %d got %b ok %b",scenario,received_info,dut.ib,dut.word_ok);
                    received_info+=1;
                    if(dut.il) outer_done+=1;
                end
                if(decision) begin
                    if(frames>=FRAMES || {crc,seq,fec}!==flags[scenario*FRAMES+frames])
                        $fatal(1,"QC record mismatch case %d frame %d flags %b",scenario,frames,{crc,seq,fec});
                    if(crc && seq && fec) accepts+=1;
                    frames+=1;
                end
                if(ov && ready) begin
                    for(lane=0;lane<64;lane+=1) if(keep[lane]) begin
                        if(payload[lane*8+:8]!==application[scenario*FRAMES*APP+bytes])
                            $fatal(1,"QC application mismatch case %d byte %d",scenario,bytes);
                        bytes+=1;
                    end
                    if(last) lasts+=1;
                end
                // Change driver indices after DUT state is sampled on the active edge.
                if(iv && ir) begin #0.1;sent+=1;end else #0.1;
                ticks+=1;
                if(ticks>WORDS*350000) $fatal(1,"QC receiver timeout case %d %d %d %d",scenario,sent,received_info,frames);
                @(negedge clk);
            end
            if(sent!=WORDS*N || bytes!=APP*accepts || inner_done!=WORDS || outer_done!=WORDS)
                $fatal(1,"QC conservation at end of case %d",scenario);
            $display("NEON_QC_RECEIVER case=%0d ticks=%0d coded=%0d info=%0d frames=%0d accepted=%0d bytes=%0d input_stalls=%0d output_stalls=%0d",
                     scenario,ticks,sent,received_info,frames,accepts,bytes,stalls,blocked);
        end
    endtask
    initial begin
        $readmemh("llr.mem",samples);$readmemh("info.mem",expected_info);
        $readmemh("status.mem",word_status);$readmemh("flags.mem",flags);$readmemh("app.mem",application);
        for(scenario=0;scenario<SCENARIOS;scenario+=1) exercise();
        $display("NEON_QC_RECEIVER_PASS");$finish;
    end
endmodule

module tb_qc_observed_reject;
    tb_qc_receiver #(.WORDS(7),.SCENARIOS(1)) window();
endmodule

module tb_qc_seven_pass;
    tb_qc_receiver #(.WORDS(7),.SCENARIOS(1),.SEVEN_PASSES(1)) window();
endmodule

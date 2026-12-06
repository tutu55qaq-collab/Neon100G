`timescale 1ns/1ps
module tb_qc267_natural_payload;
    localparam FRAMES=512,APP=3524,PAIRS=255*114;
    reg clk=0,rst=1,iv=0;always #1.6 clk=!clk;
    reg [511:0] natural_words[0:2*PAIRS-1],data;
    reg [2:0] flags[0:2*FRAMES-1];reg [7:0] reference_bytes[0:2*FRAMES*APP-1];
    integer c,sent,ticks,blocked,stalls,frames,accepted,bytes,lasts,lane;
    wire ir,ov,last,decision,crc,seq,fec;wire [511:0] payload;wire [63:0] keep;
    wire ready=c==0 || ticks%23>=3;
    neon_qc267_natural_payload dut(clk,rst,64'h100000000,iv,data,ir,ov,ready,payload,keep,last,decision,crc,seq,fec);
    initial begin
        $readmemh("natural-input.mem",natural_words);$readmemh("parallel-flags.mem",flags);
        $readmemh("parallel-app.mem",reference_bytes);
        for(c=0;c<2;c=c+1) begin
            rst=1;iv=0;sent=0;ticks=0;blocked=0;stalls=0;frames=0;accepted=0;bytes=0;lasts=0;
            repeat(5) @(negedge clk);rst=0;
            while(sent<PAIRS || frames<FRAMES || lasts<accepted) begin
                if(!iv && sent<PAIRS && ticks>=160*(sent/114)) begin iv=1;data=natural_words[c*PAIRS+sent];end
                @(posedge clk);
                if(iv && !ir) stalls+=1;
                if(ov && !ready) blocked+=1;
                if(decision) begin
                    if({crc,seq,fec}!==flags[c*FRAMES+frames])
                        $fatal(1,"Natural frame verdict case=%0d frame=%0d expected=%b actual=%b",c,frames,flags[c*FRAMES+frames],{crc,seq,fec});
                    accepted+=crc && seq && fec;frames+=1;
                end
                if(ov && ready) begin
                    for(lane=0;lane<64;lane=lane+1) if(keep[lane]) begin
                        if(payload[8*lane+:8]!==reference_bytes[c*FRAMES*APP+bytes])
                            $fatal(1,"Natural payload byte mismatch case=%0d byte=%0d",c,bytes);
                        bytes+=1;
                    end
                    if(last) lasts+=1;
                end
                if(iv && ir) begin sent+=1;#0.1;iv=0;end else #0.1;
                ticks+=1;if(ticks>80000) $fatal(1,"Natural payload timeout case=%0d pairs=%0d frames=%0d lasts=%0d",c,sent,frames,lasts);
                @(negedge clk);
            end
            if(bytes!=accepted*APP || (!c && (accepted!=512 || stalls!=0))) $fatal(1,"Natural payload coverage stalls=%d",stalls);
            $display("QC267_NATURAL_PAYLOAD case=%0d ticks=%0d pairs=%0d frames=%0d accepted=%0d bytes=%0d input_stalls=%0d output_stalls=%0d",
                c,ticks,sent,frames,accepted,bytes,stalls,blocked);
        end
        $display("QC267_NATURAL_PAYLOAD_PASS");$finish;
    end
endmodule

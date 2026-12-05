`timescale 1ns/1ps
module tb_qc_parallel_payload #(parameter LOCAL_SHORT=0);
    localparam GROUPS=255*57,FRAMES=512,APP=3524;
    reg clk=0,rst=1,iv=0;always #1.6 clk=~clk;
    reg [1022:0] input_words[0:2*GROUPS-1],data;reg [2:0] flags[0:2*FRAMES-1];
    reg [7:0] reference_bytes[0:2*FRAMES*APP-1];
    integer c,sent,ticks,stalls,blocked,decisions,accepted,bytes,lasts,lane;
    wire ir,ov,last,decision,crc,seq,fec;wire [511:0] payload;wire [63:0] keep;
    wire ready=c==0 || ticks%23>=3;
    neon_qc_parallel_payload #(.LOCAL_SHORT(LOCAL_SHORT)) dut(clk,rst,64'h100000000,iv,data,ir,ov,ready,payload,keep,last,decision,crc,seq,fec);
    initial begin
        $readmemh("parallel-constituents.mem",input_words);$readmemh("parallel-flags.mem",flags);
        $readmemh("parallel-app.mem",reference_bytes);
        for(c=0;c<2;c=c+1) begin
            rst=1;iv=0;sent=0;ticks=0;stalls=0;blocked=0;decisions=0;accepted=0;bytes=0;lasts=0;
            repeat(5) @(negedge clk);rst=0;
            while(sent<GROUPS || decisions<FRAMES || lasts<accepted) begin
                if(!iv && sent<GROUPS && (ticks%8==0 || ticks%8==3 || ticks%8==5)) begin
                    iv=1;data=input_words[c*GROUPS+sent];
                end
                @(posedge clk);
                if(iv && !ir) stalls+=1;
                if(ov && !ready) blocked+=1;
                if(decision) begin
                    if({crc,seq,fec}!==flags[c*FRAMES+decisions]) $fatal(1,"Parallel BCH frame %0d/%0d %b",c,decisions,{crc,seq,fec});
                    accepted+=crc && seq && fec;decisions+=1;
                end
                if(ov && ready) begin
                    for(lane=0;lane<64;lane+=1) if(keep[lane]) begin
                        if(payload[8*lane+:8]!==reference_bytes[c*FRAMES*APP+bytes]) $fatal(1,"Parallel outer byte %d/%d",c,bytes);
                        bytes+=1;
                    end
                    if(last) lasts+=1;
                end
                if(iv && ir) begin sent+=1;#0.1;iv=0;end else #0.1;
                ticks+=1;if(ticks>100000) $fatal(1,"Outer payload timeout %d %d %d %d",c,sent,decisions,lasts);
                @(negedge clk);
            end
            if(bytes!=accepted*APP || (!c && (accepted!=512 || stalls!=0))) $fatal(1,"Parallel throughput accounting");
            $display("NEON_QC_PARALLEL case=%0d ticks=%0d groups=%0d frames=%0d accepted=%0d bytes=%0d input_stalls=%0d output_stalls=%0d",
                c,ticks,sent,decisions,accepted,bytes,stalls,blocked);
        end
        $display("NEON_QC_PARALLEL_PASS");$finish;
    end
endmodule

module tb_qc_parallel_local;
    tb_qc_parallel_payload #(.LOCAL_SHORT(1)) test();
endmodule

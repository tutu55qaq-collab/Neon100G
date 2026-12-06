`timescale 1ns/1ps
module tb_qc267_posterior_payload;
    reg clk=0,rst=1;always #1.6 clk=!clk;
    reg [6:0] phase=0;reg [3:0] visit_no=0;reg [7742:0] pins=0;
    reg [2:0] issued=0,first=0,retired=0;reg [47:0] tags,rtags;reg [8:0] passes;
    wire space,fault,ov,last,decision,crc,seq,fec;wire [511:0] payload;wire [63:0] keep;
    neon_qc267_posterior_payload dut(clk,rst,64'h100000000,phase,visit_no,pins,issued,first,retired,tags,rtags,passes,
        space,fault,ov,1'b1,payload,keep,last,decision,crc,seq,fec);
    integer src,expected,now,p,n,beat,frames=0,bytes=0,decisions=0,retired_words=0,natural_pairs=0;
    integer t32,t480,bank_stalls=0,ch;
    initial begin
        src=$fopen("posterior.hex","r");expected=$fopen("application.bin","rb");
        repeat(5) @(negedge clk);rst=0;
        for(now=0;now<54000 && frames<512;now+=1) begin
            phase=now%84;visit_no=(now/84)%16;
            n=$fscanf(src,"%h %h %h %h %h %h %h",pins,issued,first,retired,tags,rtags,passes);
            if(n!=7) begin pins=0;issued=0;first=0;retired=0;tags=0;rtags=0;passes=0;end
            @(posedge clk);
            if(fault || (first && !space)) $fatal(1,"Ticket fault at %d",now);
            if(dut.natural_valid && !dut.natural_ready) bank_stalls+=1;
            if(dut.natural_valid && dut.natural_ready) begin
                if(dut.emitted_tag!=natural_pairs/114 || dut.emitted_pair!=natural_pairs%114 ||
                   dut.emitted_passes!=(natural_pairs/114%4==0?7:6)) $fatal(1,"Incorrect ordered natural pair %d",natural_pairs);
                natural_pairs+=1;
            end
            if(decision) begin if({crc,seq,fec}!==7) $fatal(1,"Unexpected verdict at frame %0d",decisions);decisions+=1;end
            if(ov) begin
                for(integer b=0;b<64;b+=1) if(keep[b]) begin
                    ch=$fgetc(expected);
                    if(ch<0 || payload[8*b+:8]!==ch[7:0]) $fatal(1,"Posterior output byte %0d",bytes);
                    bytes+=1;
                end
                if(last) begin frames+=1;if(frames==32)t32=now;if(frames==480)t480=now;end
            end
            @(negedge clk);
        end
        if(frames!=512 || decisions!=512 || bytes!=1804288 || natural_pairs!=255*114 || $fgetc(expected)!=-1)
            $fatal(1,"Posterior counts %0d %0d %0d %0d",frames,decisions,bytes,natural_pairs);
        $display("QC267_POSTERIOR_PASS bytes=%0d frames=%0d ticks=%0d window_ticks=%0d natural_pairs=%0d bank_stalls=%0d",
            bytes,frames,now,t480-t32,natural_pairs,bank_stalls);$finish;
    end
endmodule

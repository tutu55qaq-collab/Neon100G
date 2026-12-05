`timescale 1ns/1ps
module tb_fec_frame_check;
    reg clk=0,rst=1,iv=0,code=0,dr=0;
    reg [511:0] data; reg [63:0] seq_base;
    wire ir,dv,crc,seq,fec,deliver;
    neon_fec_frame_check dut(clk,rst,seq_base,iv,data,code,ir,dv,dr,crc,seq,fec,deliver);
    always #1.6 clk=~clk;
    integer fd,frames=0,misses=0,delivered=0,rejected=0,wrong_bits=0,wrong_delivered=0,stalls=0;
    integer consecutive=0,longest=0;
    always @(posedge clk) begin
        if(rst || !iv || !ir) consecutive=0;
        else begin consecutive+=1;if(consecutive>longest) longest=consecutive;end
    end
    integer reset_record,code_ref,crc_ref,seq_ref,errors,fields;
    reg [511:0] words[0:55];
    initial begin
        fd=$fopen("frame-input.txt","r");if(!fd) $fatal(1,"Missing FEC records");
        repeat(3) @(negedge clk);
        fields=$fscanf(fd,"%d %h %d %d %d %d\n",reset_record,seq_base,code_ref,crc_ref,seq_ref,errors);
        while(fields==6) begin
            if(reset_record) begin rst=1;iv=0;dr=1;@(negedge clk);rst=0;end
            for(integer j=0;j<56;j=j+1) if($fscanf(fd,"%h\n",words[j])!=1) $fatal(1,"Missing beat");
            for(integer j=0;j<56;j=j+1) begin
                // Put the invalid codeword indication on just one beat to test accumulation.
                iv=1;dr=1;code=(code_ref!=0 || j!=frames%56);data=words[j];
                @(posedge clk);if(!ir) $fatal(1,"Unexpected input stall");
                @(negedge clk);
            end
            iv=0;dr=(frames%31!=0);#0.1;
            if(!dv || crc!==crc_ref[0] || seq!==seq_ref[0] || fec!==code_ref[0] ||
               deliver!==(code_ref[0] && crc_ref[0] && seq_ref[0]) || ir!==dr)
                $fatal(1,"Frame %d expected CRC/seq/FEC %b%b%b got %b%b%b valid/ready/deliver %b%b%b",
                       frames,crc_ref[0],seq_ref[0],code_ref[0],crc,seq,fec,dv,ir,deliver);
            if(!dr) repeat(2) begin
                @(negedge clk);stalls+=1;
                if(!dv || ir || {crc,seq,fec}!=={crc_ref[0],seq_ref[0],code_ref[0]})
                    $fatal(1,"Verdict changed under backpressure");
            end
            misses+=(errors!=0 && crc);delivered+=deliver;rejected+=!deliver;
            wrong_bits+=errors;if(deliver) wrong_delivered+=errors;
            dr=1;frames+=1;
            fields=$fscanf(fd,"%d %h %d %d %d %d\n",reset_record,seq_base,code_ref,crc_ref,seq_ref,errors);
        end
        $display("NEON_FRAME_CRC_PASS frames=%0d accepted=%0d rejected=%0d crc_misses=%0d wrong_bits=%0d delivered_wrong_bits=%0d decision_stalls=%0d longest_input_run=%0d",frames,delivered,rejected,misses,wrong_bits,wrong_delivered,stalls,longest);
        $finish;
    end
endmodule

`timescale 1ns/1ps
module tb_qc_channel_reader #(parameter ADMITTED=0,MAX_STARTS=3);
    reg clk=0,rst=1,in_valid=0;always #1.6 clk=~clk;
    reg [4:0] chunks=0;reg [1791:0] in_data=0;reg [1:0] expected_grants=0;wire [1:0] grants;
    wire ready,released,bad;wire [6:0] issues;wire [76:0] rows;
    wire [111:0] tags;wire [69:0] indices;wire [27:0] returned;wire [1791:0] values;
    reg force_six=0;reg [2:0] inner=0,outer=0;wire control_error;
    if(ADMITTED) begin
        neon_qc_rx_admission #(.MAX_STARTS(MAX_STARTS)) admission(.clk(clk),.rst(rst),.force_six(force_six),
            .in_valid(in_valid),.in_ready(ready),.in_chunks(chunks),.inner_zero(inner),.outer_zero(outer),.grants(grants),.error(control_error));
    end else begin assign grants=expected_grants,control_error=0;end
    neon_qc_channel_reader dut(clk,rst,in_valid,chunks,in_data,ready,grants,issues,rows,tags,indices,returned,values,released,bad);
    reg [27:0] expected_mask,flags[0:3];reg [307:0] expected_rows;
    reg [1791:0] expected_data,delayed[0:3];reg [111:0] expected_tags;reg [69:0] expected_indices;
    integer f,s,d,n,t=0,writes=0,reads=0,retirements=0,starts=0;
    for(genvar b=0;b<28;b=b+1) begin
        always @(posedge clk) if(!rst && issues[b/4] && dut.ring.banks[b].index<dut.ring.push && dut.ring.banks[b].ra==dut.ring.banks[b].wa)
            $fatal(1,"same-address physical collision t=%0d bank=%0d",t,b);
    end
    initial begin
        f=$fopen("ingress.txt","r");s=$fopen("requests.hex","r");
        if(ADMITTED) begin d=$fopen("syndromes.hex","r");if(!d) $fatal(1,"missing observed syndrome flags");end
        if(!f || !s) $fatal(1,"missing receive stream or independent scoreboard");
        repeat(3) @(negedge clk);rst=0;
        while(!$feof(s)) begin
            n=$fscanf(s,"%h %h %h %h %h %h\n",expected_grants,expected_mask,expected_rows,expected_data,expected_tags,expected_indices);
            if(n!=6) $fatal(1,"short scoreboard");
            if(ADMITTED && t%84==0) begin
                n=$fscanf(d,"%d %h %h\n",force_six,inner,outer);
                if(n!=3) $fatal(1,"short syndrome vector");
            end
            chunks=0;in_valid=0;
            if(t>0 && !$feof(f)) begin
                n=$fscanf(f,"%d %h\n",chunks,in_data);
                if(n!=2) $fatal(1,"malformed ingress beat");in_valid=|chunks;
            end
            flags[t%4]=expected_mask;delayed[t%4]=expected_data;
            @(posedge clk);
            if(bad || control_error || grants!==expected_grants || (in_valid && !ready))
                $fatal(1,"admission, input or retirement t=%0d grants=%0d expected=%0d",t,grants,expected_grants);
            for(integer b=0;b<7;b=b+1) begin
                if({4{issues[b]}}!==expected_mask[4*b+:4])
                    $fatal(1,"request availability t=%0d bank=%0d got=%b expected=%h",t,b,issues[b],expected_mask[4*b+:4]);
                if(issues[b] && (rows[11*b+:11]!==expected_rows[44*b+:11] || tags[16*b+:16]!==expected_tags[16*b+:16] ||
                       indices[10*b+:10]!==expected_indices[10*b+:10]))
                    $fatal(1,"wrong read t=%0d bank=%0d row=%0d/%0d tag=%0d/%0d index=%0d/%0d",t,b,rows[11*b+:11],
                           expected_rows[44*b+:11],tags[16*b+:16],expected_tags[16*b+:16],indices[10*b+:10],expected_indices[10*b+:10]);
            end
            if(t>=3) begin
                if(returned!==flags[(t-3)%4]) $fatal(1,"unexpected returned mask t=%0d",t);
                for(integer b=0;b<28;b=b+1) if(returned[b]) begin
                    if(values[64*b+:64]!==delayed[(t-3)%4][64*b+:64]) $fatal(1,"incorrect received LLR t=%0d bank=%0d",t,b);
                    reads+=1;
                end
            end
            if(in_valid) writes+=chunks;
            retirements+=released;starts+=grants;
            @(negedge clk);t+=1;
        end
        if(starts!=255 || retirements!=starts || reads!=1044480 || writes!=reads || dut.ring.resident!=0)
            $fatal(1,"incomplete native reader %0d %0d %0d %0d",starts,retirements,reads,writes);
        $display("NEON_CHANNEL_READER_PASS clocks=%0d chunks=%0d returned_words=%0d",t,reads,retirements);$finish;
    end
endmodule

module tb_qc_admitted_reader;
    tb_qc_channel_reader #(.ADMITTED(1)) test();
endmodule

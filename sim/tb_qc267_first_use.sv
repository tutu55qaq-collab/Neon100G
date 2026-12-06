`timescale 1ns/1ps
// The reference addresses are decoded from the independent physical-port map.
module tb_qc267_first_use #(parameter TRACE=0);
    reg clk=0,rst=1,put=0;always #1.6 clk=~clk;
    reg [6:0] pair_index=0,phase=0;reg [3:0] input_slot=0,visit_index=0;
    reg [1007:0] history=0;reg [2047:0] pair_data=0;wire [266:0] issue,first;wire [46457:0] channel;
`ifdef QC267_FIRST_BOUNDARY
    neon_qc267_test_first_boundary dut(clk,rst,put,pair_index,input_slot,pair_data,phase,visit_index,history,issue,first,channel);
`else
    neon_qc267_first_use dut(clk,rst,put,pair_index,input_slot,pair_data,phase,visit_index,history,issue,first,channel);
`endif
    integer pairs,events,read_count,due,unit_no,lane,compared=0,owner;
    integer trace_file,expected_words=3,clocks=1600;
    reg [28:0] pins;reg [115:0] llrs;reg [62:0] token;reg [3:0] nibble;
    task next_event;
        read_count=$fscanf(events,"%d %d %d %h %h\n",due,unit_no,lane,pins,llrs);
        if(read_count!=5 && !$feof(events)) $fatal(1,"invalid pin census");
    endtask
    initial begin
        pairs=$fopen("pairs.hex","r");events=$fopen("first-pins.hex","r");
        if(!pairs || !events) $fatal(1,"input files");
        if(TRACE) begin
            trace_file=$fopen("first-traffic.hex","r");
            if(!trace_file || $fscanf(trace_file,"%d %d\n",expected_words,clocks)!=2) $fatal(1,"traffic header");
        end
        repeat(3) @(negedge clk);rst=0;next_event();
        for(integer t=0;t<clocks;t=t+1) begin
            phase=t%84;visit_index=(t/84)%16;put=t<384;pair_index=t%128;input_slot=t/128;
            if(TRACE && $fscanf(trace_file,"%h %h %h %h\n",put,pair_index,input_slot,token)!=4)
                $fatal(1,"traffic beat %0d",t);
            if(put && $fscanf(pairs,"%h\n",pair_data)!=1) $fatal(1,"column pair");
            if(phase==0) begin
                if(!TRACE) begin
                    token=0;
                    if(t>=420 && t<=588) begin
                        owner=(t-420)/84;token[owner]=1;token[3+owner]=1;
                        token[6+16*owner+:16]=owner;token[54+3*owner+:3]=1;
                    end
                end
                history[63*visit_index+:63]=token;
            end
            #0.3;
            while(read_count==5 && due==t) begin
                if(first[3*unit_no+lane]!==1'b1 || issue[3*unit_no+lane]!==1'b1)
                    $fatal(1,"first issue tick=%0d unit=%0d slot=%0d",t,unit_no,lane);
                for(integer e=0;e<29;e=e+1) if(pins[e]) begin
                    nibble=llrs[4*e+:4];
                    if(channel[522*unit_no+18*e+6*lane+:6]!== {{2{nibble[3]}},nibble})
                        $fatal(1,"first LLR tick=%0d unit=%0d slot=%0d edge=%0d received=%h expected=%h",
                            t,unit_no,lane,e,channel[522*unit_no+18*e+6*lane+:6],{{2{nibble[3]}},nibble});
                    compared+=1;
                end
                next_event();
            end
            @(negedge clk);
        end
        if(compared!=65536*expected_words || read_count==5) $fatal(1,"incomplete first-use coverage %0d",compared);
        $display("QC267_FIRST_PASS received_nibbles=%0d words=%0d",compared,expected_words);$finish;
    end
endmodule

module tb_qc267_first_traffic;
    tb_qc267_first_use #(.TRACE(1)) test();
endmodule

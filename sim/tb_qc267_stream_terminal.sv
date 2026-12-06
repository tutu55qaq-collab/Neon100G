`timescale 1ns/1ps
module tb_qc267_stream_terminal;
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg [6:0] phase;reg [3:0] visit_index;reg [1007:0] history=0;
    reg [7742:0] signs;wire [46457:0] updated;
    for(genvar k=0;k<7743;k=k+1) assign updated[6*k+:6]={signs[k],5'd0};
    wire [2:0] iq,oq,valid;wire [47:0] tags;wire [5:0] group_no;wire [3068:0] hard;
    neon_qc267_final_signs dut(clk,rst,phase,visit_index,history,updated,iq,oq,valid,tags,group_no,hard);
    integer fd,tick=0,scanned=0,stops=0,outer=0;
    reg [62:0] grant;reg [2:0] expected_valid,qmask,qexpected,bmask,bexpected;
    reg [47:0] expected_tags;reg [5:0] expected_group;reg [3068:0] expected_hard;
    initial begin
        fd=$fopen("terminal.hex","r");if(!fd) $fatal(1,"missing terminal vectors");
        phase=0;visit_index=0;signs=0;repeat(3) @(negedge clk);rst=0;
        while($fscanf(fd,"%h %h %h %h %h %h %h %h %h %h\n",signs,grant,expected_valid,expected_tags,
                      expected_group,expected_hard,qmask,qexpected,bmask,bexpected)==10) begin
            phase=tick%84;visit_index=tick/84;
            #0.2;
            if(valid!==expected_valid) $fatal(1,"scan validity tick %0d",tick);
            for(integer j=0;j<3;j=j+1) if(valid[j]) begin
                if(tags[16*j+:16]!==expected_tags[16*j+:16] || group_no!==expected_group ||
                   hard[1023*j+:1023]!==expected_hard[1023*j+:1023])
                    $fatal(1,"hard payload slot %0d group %0d tick %0d",j,group_no,tick);
                scanned+=1;
            end
            if((iq&qmask)!==qexpected || (oq&bmask)!==bexpected)
                $fatal(1,"stop tick %0d inner %b/%b mask %b outer %b/%b mask %b",tick,iq,qexpected,qmask,oq,bexpected,bmask);
            stops+=$countones(qmask);outer+=$countones(bmask);
            @(posedge clk);if(phase==0) history[63*visit_index+:63]<=grant;
            tick+=1;@(negedge clk);
        end
        $display("QC267_STREAM_TERMINAL_PASS groups=%0d inner=%0d sixth=%0d",scanned,stops,outer);$finish;
    end
endmodule

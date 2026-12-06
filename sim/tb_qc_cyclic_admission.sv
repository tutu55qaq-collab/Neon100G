`timescale 1ns/1ps
module tb_qc_cyclic_admission #(parameter MAX_STARTS=3,GROUPS=14);
    reg clk=0,rst=1,force_six=0; always #1.6 clk=~clk;
    reg [1:0] available=0;
    reg [3:0] dg=0; reg [2:0] dv=0,inner=0,outer=0; reg [47:0] ids=0;
    wire visit,late,bad; wire [1:0] take; wire [2:0] active,first,retired;
    wire [47:0] tags,rtags; wire [8:0] passes,rpasses; wire [3:0] group_number;
    neon_qc_cyclic_admission #(.MAX_STARTS(MAX_STARTS),.GROUPS(GROUPS)) dut(clk,rst,1'b1,force_six,available,dg,dv,inner,outer,ids,
      visit,take,active,first,tags,passes,group_number,retired,rtags,rpasses,late,bad);
    integer input_file,n,row=0,words=0,issues=0,starts=0;
    integer forced,avail,group_expected,taken,active_expected,first_expected,rounds_expected;
    integer decision_group,decision_mask,inner_mask,outer_mask,stop_mask,stop_counts;
    reg [47:0] tags_expected,decision_ids;
    initial begin
        input_file=$fopen("visits.txt","r");if(!input_file) $fatal(1,"missing visits");
        @(negedge clk);rst=0;
        while(!$feof(input_file)) begin
            n=$fscanf(input_file,"%d %d %d %d %h %h %h %h %d %h %h %h %h %h %h\n",
                forced,avail,group_expected,taken,active_expected,first_expected,tags_expected,rounds_expected,
                decision_group,decision_mask,inner_mask,outer_mask,decision_ids,stop_mask,stop_counts);
            if(n!=15) $fatal(1,"bad visit trace row=%0d",row);
            force_six=forced;available=avail;dv=0;
            for(integer phase=0;phase<84;phase=phase+1) begin
                if(phase==79) begin dg=decision_group;dv=decision_mask;inner=inner_mask;outer=outer_mask;ids=decision_ids;end
                else dv=0;
                #0.2;
                if(visit!==(phase==0)) $fatal(1,"wrong visit phase");
                if(phase==0) begin
                    if(group_number!==group_expected[3:0] || take!==taken[1:0] || active!==active_expected[2:0] ||
                       first!==first_expected[2:0] || tags!==tags_expected || passes!==rounds_expected[8:0])
                        $fatal(1,"grant row=%0d got=%x %x %x %x %x expected=%x %x %x %x %x",
                          row,take,active,first,tags,passes,taken,active_expected,first_expected,tags_expected,rounds_expected);
                    for(integer j=0;j<3;j=j+1) if(active[j]) issues=issues+1;
                    starts=starts+take;
                end
                @(posedge clk);#0.3;
                if(late || bad || retired!==(phase==79?stop_mask[2:0]:3'd0)) $fatal(1,"decision row=%0d phase=%0d",row,phase);
                for(integer j=0;j<3;j=j+1) if(retired[j]) begin
                    if(rtags[16*j+:16]!==decision_ids[16*j+:16] || rpasses[3*j+:3]!==stop_counts[3*j+:3])
                        $fatal(1,"wrong retired word");words=words+1;
                end
                @(negedge clk);
            end
            row=row+1;
        end
        if(words!=starts) $fatal(1,"lost or duplicated words");
        dg=0;dv=1;@(posedge clk);#0.3;
        if(!bad || |retired) $fatal(1,"stale feedback accepted");
        $display("NEON_CYCLIC_ADMISSION_PASS visits=%0d starts=%0d issues=%0d words=%0d",row,starts,issues,words);
        $finish;
    end
endmodule

module tb_qc_single_admission;
    tb_qc_cyclic_admission #(.MAX_STARTS(1)) test();
endmodule

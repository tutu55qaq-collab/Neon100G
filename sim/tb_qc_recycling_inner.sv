`timescale 1ns/1ps
module tb_qc_recycling_inner #(parameter INDEPENDENT=0);
    localparam CONTROL=INDEPENDENT?267:89;
    reg clk=0,rst=1;always #1.6 clk=~clk;
    reg [CONTROL-1:0] issue=0,first=0;reg [46457:0] channel=0;
    wire ready;wire [CONTROL-1:0] retire;wire [46457:0] updated;
    neon_qc_recycling_inner dut(clk,rst,issue,first,channel,ready,retire,updated);
`ifdef NEON_QC_TERMINAL
    qc_sample_terminal capture(clk,rst,retire,updated);
`endif
    reg [46457:0] expected[0:7];
    reg [CONTROL-1:0] validity[0:7];reg [88:0] wide[0:7];
    reg [521:0] received,result;
    integer f,n,tick=0,when_due,unit,degree,active,clean,checks=0,edges=0,last=0,slot;
    task next_event;
        n=$fscanf(f,"%d %d %d %d %d %h %h\n",when_due,unit,degree,active,clean,received,result);
        if(n!=7 && !$feof(f)) $fatal(1,"bad trace at %0d",tick);
    endtask
    initial begin
        f=$fopen("events.hex","r");if(!f) $fatal(1,"missing independent receive trace");
        #140;repeat(2) @(negedge clk);rst=0;
        while(!ready) @(negedge clk);
        next_event();
        while(n==7 || tick<=last+8) begin
            issue=0;first=0;channel=0;
            while(n==7 && when_due==tick) begin
                if(INDEPENDENT) begin
                    if(|issue[3*unit+:3]) $fatal(1,"two lifted checks on one triplet");
                    issue[3*unit+:3]=active[2:0];first[3*unit+:3]=clean[2:0];
                end else begin
                    if(issue[unit]) $fatal(1,"two lifted checks issued on one unit");
                    issue[unit]=1;first[unit]=|clean;
                end
                channel[522*unit+:522]=received;
                expected[tick%8][522*unit+:522]=result;
                wide[tick%8][unit]=(degree==29);
                last=tick;next_event();
            end
            validity[tick%8]=issue;
            @(posedge clk);#0.4;
            if(tick>=7) begin
`ifdef NEON_QC_TERMINAL
                capture.sample(tick);
`endif
                slot=(tick-7)%8;
                if(retire!==validity[slot]) $fatal(1,"wrong retirement clock %0d",tick);
                for(integer u=0;u<89;u=u+1) for(integer j=0;j<3;j=j+1)
                  if(retire[INDEPENDENT?3*u+j:u]) begin
                    for(integer e=0;e<28+wide[slot][u];e=e+1) begin
                        if(updated[522*u+18*e+6*j+:6]!==expected[slot][522*u+18*e+6*j+:6])
                            $fatal(1,"posterior feedback mismatch issue=%0d unit=%0d word=%0d pin=%0d got=%h wanted=%h",
                                tick-7,u,j,e,updated[522*u+18*e+6*j+:6],expected[slot][522*u+18*e+6*j+:6]);
                        edges=edges+1;
                    end
                    checks=checks+1;
                end
            end
            @(negedge clk);tick=tick+1;
        end
        if(checks!=155904 || edges!=4462080) $fatal(1,"incomplete posterior trace %0d %0d",checks,edges);
`ifdef NEON_QC_TERMINAL
        issue=0;first=0;capture.finish_words();
`endif
        $display("NEON_CYCLIC_INNER_PASS checks=%0d edges=%0d",checks,edges);$finish;
    end
endmodule

module tb_qc_recycling_independent;
    tb_qc_recycling_inner #(.INDEPENDENT(1)) test();
endmodule

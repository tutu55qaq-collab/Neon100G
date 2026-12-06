`timescale 1ns/1ps
// Inject independent final-edge observations at the SLR3 CNU pins. The
// production sign packing, control crossings, exact detectors and return
// registers run normally. The full receiver test supplies actual LLRs.
module tb_qc267_sign_boundary;
    reg clk=0,rst=1;always #1.6 clk=~clk;
    neon_qc267_receiver dut(.clk(clk),.rst(rst),.adaptive(1'b1),.sequence_base(64'd0),
        .in_valid(1'b0),.in_chunks(5'd0),.llrs(1792'd0),.out_ready(1'b1));
    reg [7742:0] pins=0;wire [46457:0] updated;
    for(genvar k=0;k<7743;k=k+1) assign updated[6*k+:6]={pins[k],5'd0};
    reg [62:0] grant=0;reg [2:0] qc_mask,qc_expected,bch_mask,bch_expected;
    reg [6:0] phase=0;reg [3:0] visit_index=0;
    integer fd,tick=0,qc_count=0,bch_count=0,fields,epoch;
    initial begin
        force dut.warm=1'b1;force dut.updated=updated;
        force dut.phase=phase;force dut.visit_index=visit_index;
        force dut.issued=grant[2:0];force dut.first=grant[2:0];
        force dut.tags=grant[53:6];force dut.passes=grant[62:54];
        force dut.retired=3'b0;force dut.grants=2'b0;
        repeat(5) @(negedge clk);rst=0;
        for(epoch=0;epoch<2;epoch=epoch+1) begin
            fd=$fopen("boundary.hex","r");if(!fd) $fatal(1,"missing independent decisions");
            while(!$feof(fd)) begin
                fields=$fscanf(fd,"%h %h %h %h %h %h\n",pins,grant,qc_mask,qc_expected,bch_mask,bch_expected);
                if(fields==6) begin
                    phase=tick%84;visit_index=tick/84;
                    #0.2;
                    if(tick>3 && (dut.front_phase!==(tick+2)%84 || dut.front_visit!==(((tick+2)/84)%16)))
                        $fatal(1,"SLR2 first-use phase/visit mismatch at %0d",tick);
                    if((dut.inner_zero & qc_mask)!==qc_expected || (dut.outer_zero & bch_mask)!==bch_expected)
                        $fatal(1,"stop at SLR3 tick=%0d QC=%b/%b BCH=%b/%b masks=%b,%b",
                            tick,dut.inner_zero,qc_expected,dut.outer_zero,bch_expected,qc_mask,bch_mask);
                    qc_count+=$countones(qc_mask);bch_count+=$countones(bch_mask);
                    @(negedge clk);tick+=1;
                end
            end
            $fclose(fd);pins=0;grant=0;
            // Run the second set after both the four-bit visit index and
            // the signed tag stimulus have wrapped.
            if(epoch==0) while(tick<32*84) begin
                phase=tick%84;visit_index=tick/84;@(negedge clk);tick+=1;
            end
        end
        if(qc_count!=40 || bch_count!=16) $fatal(1,"incomplete decision coverage");
        $display("QC267_SIGN_BOUNDARY_PASS qc=%0d sixth=%0d forward=2 feedback=2",qc_count,bch_count);
        $finish;
    end
endmodule

`timescale 1ns/1ps
module tb_qc_state38;
    reg [39:0] raw;
    reg odd_degree;
    wire [37:0] stored;
    wire [39:0] recovered;
    neon_qc_state_pack encoder(raw,stored);
    neon_qc_state_unpack decoder(stored,odd_degree,recovered);
    integer states=0,messages=0;
    reg [27:0] prefix;
    reg [2:0] wanted,observed;
    initial begin
        for(integer degree=28;degree<=29;degree=degree+1)
        for(integer lo=0;lo<8;lo=lo+1)
        for(integer hi=lo;hi<8;hi=hi+1)
        for(integer index=0;index<degree;index=index+1)
        for(integer pattern=0;pattern<30;pattern=pattern+1) begin
            odd_degree=degree==29;
            prefix=pattern==28?28'd0:pattern==29?{28{1'b1}}:(28'd1<<pattern);
            raw={odd_degree && (^prefix),prefix,index[4:0],hi[2:0],lo[2:0]};
            #0.001;
            if(raw[39:11]!==recovered[39:11]) $fatal(1,"Extrinsic sign loss");
            for(integer edge_id=0;edge_id<degree;edge_id=edge_id+1) begin
                wanted=edge_id==index?hi[2:0]:lo[2:0];
                observed=edge_id==recovered[10:6]?recovered[5:3]:recovered[2:0];
                if(observed!==wanted) $fatal(1,"Minimum or exceptional edge loss");
                messages++;
            end
            states++;
        end
        $display("NEON_QC_STATE_PASS states=%0d messages=%0d",states,messages);
        $finish;
    end
endmodule

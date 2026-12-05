// The hard-decision banks return 16 consecutive check-order bits per column.
// Read groups 0..15,0..14. From return 15 onward each fixed graph tap can
// take its required group from the current sample or its 15 older samples.
module neon_qc_scan_syndrome16(
    input wire clk,rst,start,sample_valid,input wire [4095:0] column_signs,
    output reg phase_valid,output reg [3:0] phase,output reg [463:0] phase_checks,
    output wire finished,output wire nonzero
);
    `include "rtl/qc_matrix_geometry.svh"
    reg [4:0] sample_number;
    reg group_valid,word_bad;reg [3:0] group_phase;
    wire [255:0] taps[0:255];
    for(genvar c=0;c<256;c=c+1) begin : column
        // Only graph-selected fixed taps have fanout. No random-address port.
        reg [239:0] previous;
        always @(posedge clk) if(sample_valid) previous<={previous[223:0],column_signs[16*c+:16]};
        assign taps[c]={previous,column_signs[16*c+:16]};
    end
    for(genvar r=0;r<29;r=r+1) begin : row
        localparam D=qc_check_degree(r);
        for(genvar j=0;j<16;j=j+1) begin : lifted
            wire [29:0] terms;
            for(genvar e=0;e<30;e=e+1) begin : operand
                if(e<D) begin
                    localparam C=qc_check_column(r,e);
                    localparam OFFSET=(256+qc_check_shift(r,e)-qc_last_shift(C))%256;
                    localparam LAG=(31-(j+OFFSET)/16)%16;
                    assign terms[e]=taps[C][16*LAG+(j+OFFSET)%16];
                end else assign terms[e]=0;
            end
            reg [4:0] partial;
            for(genvar g=0;g<5;g=g+1) begin : parity_group
                always @(posedge clk) partial[g]<=^terms[6*g+:6];
            end
            always @(posedge clk) phase_checks[16*r+j]<=^partial;
        end
    end
    assign finished=phase_valid && phase==15;
    assign nonzero=word_bad || (|phase_checks);
    always @(posedge clk) begin
        if(rst || start) begin
            sample_number<=0;group_valid<=0;phase_valid<=0;word_bad<=0;
        end else begin
            if(sample_valid) sample_number<=sample_number+1'b1;
            group_valid<=sample_valid && sample_number>=15 && sample_number<=30;
            group_phase<=sample_number[3:0]+1'b1;
            phase_valid<=group_valid;phase<=group_phase;
            if(phase_valid) word_bad<=nonzero;
        end
    end
endmodule

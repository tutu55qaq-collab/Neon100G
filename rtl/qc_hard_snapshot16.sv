// Final signs produced by one QC layer share the write address. Store them
// in one wide block RAM per nonempty layer, across all contexts and groups.
// A selected immutable word is gathered in sixteen reads for verification,
// BCH probing or ordered delivery. A new write invalidates its cached copy.
module neon_qc_hard_snapshot16 #(parameter C=4,SCAN_SYNDROME=0)(
    input wire clk,rst,retire,input wire [$clog2(C)-1:0] wr_ctx,input wire [4:0] wr_layer,
    input wire [3:0] wr_group,input wire [3247:0] posterior,
    input wire request,input wire [$clog2(C)-1:0] wanted_ctx,input wire [2:0] wanted_pass,
    output reg valid,output reg [$clog2(C)-1:0] saved_ctx,output reg [2:0] saved_pass,
    output wire [65535:0] natural,output reg saved_bad
);
    `include "rtl/qc_matrix_geometry.svh"
    `include "rtl/qc_link_layout.svh"
    function automatic integer columns_before(input integer layer,col);
        integer count;
        begin
            count=0;
            for(integer i=0;i<col;i=i+1) if(qc_last_row(i)==layer) count=count+1;
            columns_before=count;
        end
    endfunction
    reg scanning,draining,rv;reg [4:0] group_number,returned_group;
    wire read_enable=scanning && !draining;
    wire begin_scan=!scanning && request && (!valid || saved_ctx!=wanted_ctx || saved_pass!=wanted_pass);
    wire checked,check_bad;
    wire [4095:0] returned_signs;
    if(SCAN_SYNDROME) begin : serial_verification
        neon_qc_scan_syndrome16 checker16(.clk(clk),.rst(rst),.start(begin_scan),.sample_valid(rv),
            .column_signs(returned_signs),.phase_valid(),.phase(),.phase_checks(),.finished(checked),.nonzero(check_bad));
    end else assign {checked,check_bad}={rv && returned_group==15,1'b0};
    always @(posedge clk) begin
        if(rst) begin valid<=0;scanning<=0;draining<=0;rv<=0;group_number<=0;returned_group<=0;saved_ctx<=0;saved_pass<=0;saved_bad<=0;end
        else begin
            rv<=read_enable;returned_group<=group_number;
            if(retire && wr_ctx==saved_ctx) valid<=0;
            if(begin_scan) begin
                saved_ctx<=wanted_ctx;saved_pass<=wanted_pass;group_number<=0;
                draining<=0;scanning<=1;valid<=0;
            end
            if(read_enable) begin
                group_number<=group_number+1'b1;
                if(group_number==(SCAN_SYNDROME?30:15)) draining<=1;
            end
            if(checked) begin scanning<=0;valid<=1;saved_bad<=check_bad;end
        end
    end
    for(genvar r=0;r<29;r=r+1) begin : final_layer
        localparam N=columns_before(r,256);
        if(N!=0) begin : active
            wire [16*N-1:0] input_bits;reg [16*N-1:0] q;
            (* ram_style="block" *) reg [16*N-1:0] memory[0:16*C-1];
            always @(posedge clk) begin
                if(retire && wr_layer==r) memory[{wr_ctx,wr_group}]<=input_bits;
                if(read_enable) q<=memory[{saved_ctx,group_number[3:0]}];
            end
            for(genvar c=0;c<256;c=c+1) if(qc_last_row(c)==r) begin : column
                localparam SLOT=columns_before(r,c),E=qc_link_last_bank(c),SHIFT=qc_last_shift(c);
                wire [255:0] check_order;
                assign returned_signs[16*c+:16]=q[16*SLOT+:16];
                for(genvar j=0;j<16;j=j+1) assign input_bits[16*SLOT+j]=posterior[203*j+7*E+6];
                for(genvar g=0;g<16;g=g+1) begin : lift_group
                    reg [15:0] sample;
                    always @(posedge clk) if(rv && returned_group==g) sample<=q[16*SLOT+:16];
                    assign check_order[16*g+:16]=sample;
                end
                assign natural[256*c+:256]={check_order,check_order}>>(256-SHIFT);
            end
        end
    end
endmodule

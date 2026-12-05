// The 256-lift engine retires all signs of a layer at once. Each column's
// last operand bank is its only writer. Read one column per bank per clock
// into a stable natural-order word for the syndrome and BCH clients.
module neon_qc_hard_snapshot256 #(parameter C=16)(
    input wire clk,rst,retire,input wire [$clog2(C)-1:0] wr_ctx,input wire [4:0] wr_layer,
    input wire [51967:0] posterior,input wire request,input wire [$clog2(C)-1:0] wanted_ctx,
    input wire [2:0] wanted_pass,output reg valid,output reg [$clog2(C)-1:0] saved_ctx,
    output reg [2:0] saved_pass,output wire [65535:0] natural
);
    `include "rtl/qc_matrix_geometry.svh"
    `include "rtl/qc_link_layout.svh"
    function automatic integer preceding(input integer bank,col);
        integer count;
        begin
            count=0;
            for(integer k=0;k<col;k=k+1) if(qc_link_last_bank(k)==bank) count=count+1;
            preceding=count;
        end
    endfunction
    function automatic integer longest_bank();
        integer largest,count;
        begin
            largest=0;
            for(integer k=0;k<29;k=k+1) begin
                count=preceding(k,256);
                if(count>largest) largest=count;
            end
            longest_bank=largest;
        end
    endfunction
    localparam SLOTS=longest_bank(),SW=$clog2(SLOTS+1);
    reg scanning,returned;reg [SW-1:0] slot,returned_slot;
    wire read_next=scanning && slot<SLOTS;
    always @(posedge clk) begin
        if(rst) begin valid<=0;saved_ctx<=0;saved_pass<=0;scanning<=0;returned<=0;slot<=0;returned_slot<=0;end
        else begin
            returned<=read_next;returned_slot<=slot;
            if(retire && wr_ctx==saved_ctx) valid<=0;
            if(!scanning && request && (!valid || wanted_ctx!=saved_ctx || wanted_pass!=saved_pass)) begin
                valid<=0;saved_ctx<=wanted_ctx;saved_pass<=wanted_pass;slot<=0;scanning<=1;
            end
            if(read_next) slot<=slot+1'b1;
            if(returned && returned_slot==SLOTS-1) begin valid<=1;scanning<=0;end
        end
    end
    for(genvar b=0;b<29;b=b+1) begin : bank
        localparam N=preceding(b,256),AW=$clog2(C*N);
        function automatic integer final_slot(input integer layer);
            integer count;
            begin
                final_slot=N;count=0;
                for(integer c=0;c<256;c=c+1) if(qc_link_last_bank(c)==b) begin
                    if(qc_last_row(c)==layer) final_slot=count;
                    count=count+1;
                end
            end
        endfunction
        if(N!=0) begin : active
            reg [SW-1:0] write_slots[0:31];
            initial for(integer r=0;r<32;r=r+1) write_slots[r]=final_slot(r);
            wire [SW-1:0] target=write_slots[wr_layer];
            wire [AW-1:0] wa=wr_ctx*N+target,ra=saved_ctx*N+slot;
            wire [255:0] signs,q;
            for(genvar j=0;j<256;j=j+1) assign signs[j]=posterior[203*j+7*b+6];
            neon_qc_wide_post #(.WIDTH(256),.DEPTH(C*N),.ULTRA_SLICES(0))
                memory(clk,retire && target<N,read_next && slot<N,wa,ra,signs,q);
            for(genvar c=0;c<256;c=c+1) if(qc_link_last_bank(c)==b) begin : column
                localparam INDEX=preceding(b,c),SHIFT=qc_last_shift(c);
                reg [255:0] column_bits;
                always @(posedge clk) if(returned && returned_slot==INDEX) column_bits<=q;
                assign natural[256*c+:256]={column_bits,column_bits}>>(256-SHIFT);
            end
        end
    end
endmodule

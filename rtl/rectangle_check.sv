// Scan a hard word in row order. A proposed flip commits only if its full syndrome is zero.
module neon_rectangle_check #(parameter EXPORT_SYNDROMES=0)(
    input wire clk,rst,start,row_valid,input wire [255:0] data,
    output reg done,clean,rectangle,output reg [255:0] failed_rows,failed_cols,
    input wire [7:0] query,output wire [16:0] query_row,query_col
);
    `include "rtl/bch256_math.svh"
    localparam IDLE=0,ROWS=1,COLS=2,REPORT=3;
    reg [1:0] state;
    reg [7:0] index_q;
    wire [16:0] tags[0:255];
    for(genvar i=0;i<256;i=i+1) assign tags[i]=neon_tag(i);
    wire [16:0] row_s;
    for(genvar k=0;k<17;k=k+1) begin : check_bits
        localparam [255:0] MASK=neon_check_mask(k);
        assign row_s[k]=^(data&MASK);
    end
    reg [16:0] columns[0:255];
    if(EXPORT_SYNDROMES) begin : retain
        (* ram_style="distributed" *) reg [16:0] rows[0:255];
        always @(posedge clk) if(state==ROWS && row_valid) rows[index_q]<=row_s;
        assign query_row=rows[query];assign query_col=columns[query];
    end else begin
        assign query_row=0;assign query_col=0;
    end
    reg [16:0] row_common,col_common,row_tag,col_tag;
    reg [2:0] nr,nc;
    reg inconsistent;
    wire [16:0] col_s=columns[index_q],position_tag=tags[index_q];
    always @(posedge clk) begin
        done<=0;
        if(rst) state<=IDLE;
        else case(state)
            IDLE: if(start) begin
                nr<=0; nc<=0; row_tag<=0; col_tag<=0; row_common<=0; col_common<=0;
                failed_rows<=0; failed_cols<=0; inconsistent<=0; index_q<=0; state<=ROWS;
            end
            ROWS: if(row_valid) begin
                for(integer i=0;i<256;i=i+1)
                    columns[i]<=(index_q==0 ? 17'd0 : columns[i])^(data[i]?position_tag:17'd0);
                if(row_s!=0) begin
                    failed_rows[index_q]<=1; row_tag<=row_tag^position_tag;
                    if(nr==0) row_common<=row_s; else if(row_s!=row_common) inconsistent<=1;
                    if(nr<5) nr<=nr+1;
                end
                index_q<=index_q+1;
                if(index_q==255) state<=COLS;
            end
            COLS: begin
                if(col_s!=0) begin
                    failed_cols[index_q]<=1; col_tag<=col_tag^position_tag;
                    if(nc==0) col_common<=col_s; else if(col_s!=col_common) inconsistent<=1;
                    if(nc<5) nc<=nc+1;
                end
                index_q<=index_q+1;
                if(index_q==255) state<=REPORT;
            end
            REPORT: begin
                clean<=nr==0 && nc==0;
                rectangle<=nr>=3 && nr<=4 && nc>=3 && nc<=4 && !inconsistent &&
                           row_common==col_tag && col_common==row_tag;
                done<=1; state<=IDLE;
            end
        endcase
    end
endmodule

// Each visit admits at most one new tag. At most one of its three lanes
// can therefore be on pass six. Its bank writes travel with the row and
// visit tag through two registers. Natural retirement has its own read port.
module neon_qc267_sixth_store(input wire clk,rst,input wire [1739:0] write_records,
    input wire read_quad,input wire [3:0] batch,input wire [5:0] quad,
    output wire valid,output wire [3:0] result_batch,output wire clean);
    `include "rtl/qc267_sign_layout.svh"
    wire [9:0] ra={batch,quad};wire [1023:0] natural_bits;
    for(genvar stripe=0;stripe<4;stripe=stripe+1) begin : columns
        wire [251:0] chunks;wire [3:0] extras;
        for(genvar b=0;b<15;b=b+1) begin : bank
            localparam ID=b==14?56+stripe:14*stripe+b,N=b==14?4:18;
            wire [28:0] record=write_records[29*ID+:29];
            (* ram_style="block" *) reg [N-1:0] mem[0:1023];reg [N-1:0] q;
            always @(posedge clk) begin
                if(record[28]) mem[record[27:18]]<=record[N-1:0];
                if(read_quad) q<=mem[ra];
            end
            if(b==14) assign extras=q;else assign chunks[18*b+:18]=q;
        end
        wire [11:0] desc=sign_orientation({quad,stripe[1:0]});
        neon_qc267_unlift #(.MULT(MULT)) unpack(clk,desc,chunks,extras,natural_bits[256*stripe+:256]);
    end
    reg [7:0] live;reg [9:0] id[0:7];
    always @(posedge clk) begin
        if(rst) live<=0;else live<={live[6:0],read_quad};
        id[0]<={batch,quad};
        for(integer j=1;j<8;j=j+1) id[j]<=id[j-1];
    end
    neon_qc267_column_probe gf(clk,rst,live[7],id[7][5:0],id[7][9:6],natural_bits,valid,result_batch,clean);
endmodule

module neon_qc267_probe_link #(parameter LOCAL=0)(input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [47:0] sixth_history,input wire [1739:0] write_records,output wire [2:0] outer_zero);
    `include "rtl/qc267_sign_layout.svh"
    localparam PERIOD=84,FIRST=FIRST_QUAD%PERIOD,AGE=FIRST_QUAD/PERIOD;
    wire [6:0] position=phase>=FIRST?phase-FIRST:phase+PERIOD-FIRST;
    wire [3:0] batch=visit_index-AGE-(phase<FIRST);
    wire take=position<57 && (|sixth_history[3*batch+:3]);
    wire [1750:0] request={take && !rst,batch,position[5:0],write_records};
    wire [1750:0] bank_request;
    if(LOCAL) assign bank_request=request;
    else begin : forward_link
        (* shreg_extract="no" *) reg [1750:0] tx,rx;
        always @(posedge clk) begin tx<=request;rx<=tx;end
        assign bank_request=rx;
    end
    wire valid,clean;wire [3:0] result_batch;
    neon_qc267_sixth_store banks(clk,rst,bank_request[1739:0],bank_request[1750],
        bank_request[1749:1746],bank_request[1745:1740],valid,result_batch,clean);
    wire [5:0] response;
    if(LOCAL) assign response={valid,clean,result_batch};
    else begin : feedback_link
        (* shreg_extract="no" *) reg [5:0] tx,rx;
        always @(posedge clk) begin tx<={valid,clean,result_batch};rx<=tx;end
        assign response=rx;
    end
    reg [15:0] result;
    always @(posedge clk) begin
        if(rst) result<=0;else if(response[5]) result[response[3:0]]<=response[4];
    end
    wire [3:0] due=visit_index-4'd9;
    assign outer_zero=sixth_history[3*due+:3] & {3{result[due]}};
endmodule

module neon_qc267_local_probe(input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [47:0] sixth_history,input wire [1739:0] write_records,output wire [2:0] outer_zero);
    neon_qc267_probe_link #(.LOCAL(1)) probe(clk,rst,phase,visit_index,sixth_history,write_records,outer_zero);
endmodule

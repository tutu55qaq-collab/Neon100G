// Six consecutive minima of {reliability, wrap, coordinate}. At equal reliability
// and wrap, the left subtree contains the earlier coordinate.
module neon_weak_tournament #(parameter COUNT=6)(
    input wire clk, input wire [1023:0] llr, input wire [7:0] tie_start,
    output wire [13*COUNT-1:0] ordered
);
    wire [1023:0] keys[0:COUNT-1];
    wire [255:0] blocked[0:COUNT-1];
    assign blocked[0]=0;
    for(genvar i=0;i<256;i=i+1) begin : classify
        wire [3:0] value=llr[4*i+:4];
        wire [2:0] magnitude=value[3]?-value:value;
        assign keys[0][4*i+:4]={magnitude,i<tie_start};
    end
    for(genvar rank=0;rank<COUNT;rank=rank+1) begin : select_rank
        wire [12:0] node[1:511];
        for(genvar i=0;i<256;i=i+1)
            assign node[256+i]={blocked[rank][i],keys[rank][4*i+:4],i[7:0]};
        // Adjacent coordinate groups merge locally. Two levels between registers
        // give four clocks per winner while accepting a new component every clock.
        for(genvar level=0;level<8;level=level+1) begin : level_merge
            localparam WIDTH=128>>level;
            for(genvar n=WIDTH;n<2*WIDTH;n=n+1) begin : group_merge
                wire [12:0] left=node[2*n],right=node[2*n+1];
                wire [12:0] earlier=left[12:8]<=right[12:8]?left:right;
                if(level%2) begin
                    reg [12:0] selected;
                    always @(posedge clk) selected<=earlier;
                    assign node[n]=selected;
                end else assign node[n]=earlier;
            end
        end
        if(rank<COUNT-1) begin : next_rank
            wire [255:0] prior;
            neon_vector_delay #(.WIDTH(1280),.DEPTH(4)) align(
                clk,{keys[rank],blocked[rank]},{keys[rank+1],prior});
            for(genvar i=0;i<256;i=i+1)
                assign blocked[rank+1][i]=prior[i] || node[1][7:0]==i;
            neon_vector_delay #(.WIDTH(13),.DEPTH(4*(COUNT-1-rank))) save_winner(clk,node[1],ordered[13*rank+:13]);
        end else assign ordered[13*rank+:13]=node[1];
    end
endmodule

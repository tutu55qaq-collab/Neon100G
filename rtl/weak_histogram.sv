// Prefix counts per reliability class give the global stable rank of each position.
// Counts saturate at six because only the first six coordinates are requested.
module neon_weak_histogram(input wire clk,input wire [1023:0] llr,input wire [7:0] tie_start,
                           output wire [77:0] ordered);
    function automatic [2:0] sum6(input [2:0] a,b);
        reg [3:0] s;
        begin s={1'b0,a}+b;sum6=s>=6?3'd6:s[2:0];end
    endfunction
    function automatic [2:0] count6(input [7:0] mask);
        reg [3:0] s;
        begin
            s={3'd0,mask[0]}+mask[1]+mask[2]+mask[3]+mask[4]+mask[5]+mask[6]+mask[7];
            count6=s>=6?3'd6:s[2:0];
        end
    endfunction
    wire [1023:0] keys,delayed_keys;
    for(genvar i=0;i<256;i=i+1) begin : classify
        wire [3:0] v=llr[4*i+:4];
        wire [2:0] magnitude=v[3]?-v:v;
        assign keys[4*i+:4]={magnitude,i<tie_start};
    end
    wire [47:0] hist[1:63],prefix[1:63];
    for(genvar block=0;block<32;block=block+1) begin : groups
        for(genvar c=0;c<16;c=c+1) begin : bin
            wire [7:0] marked;
            for(genvar i=0;i<8;i=i+1) assign marked[i]=keys[4*(8*block+i)+:4]==c;
            reg [2:0] count;
            always @(posedge clk) count<=count6(marked);
            assign hist[32+block][3*c+:3]=count;
        end
    end
    for(genvar node=1;node<32;node=node+1) begin : totals
        for(genvar c=0;c<16;c=c+1) begin : bin
            reg [2:0] count;
            always @(posedge clk) count<=sum6(hist[2*node][3*c+:3],hist[2*node+1][3*c+:3]);
            assign hist[node][3*c+:3]=count;
        end
    end
    wire [2:0] lower[0:16];
    assign lower[0]=0;
    for(genvar c=0;c<16;c=c+1) begin : root
        assign lower[c+1]=sum6(lower[c],hist[1][3*c+:3]);
        reg [2:0] base;
        always @(posedge clk) base<=lower[c];
        assign prefix[1][3*c+:3]=base;
    end
    for(genvar depth=0;depth<5;depth=depth+1) begin : descend
        for(genvar k=0;k<(1<<depth);k=k+1) begin : branch
            localparam NODE=(1<<depth)+k;
            wire [47:0] left_count;
            neon_vector_delay #(.WIDTH(48),.DEPTH(2+2*depth)) align(clk,hist[2*NODE],left_count);
            for(genvar c=0;c<16;c=c+1) begin : bin
                reg [2:0] a,b;
                always @(posedge clk) begin a<=prefix[NODE][3*c+:3];b<=sum6(prefix[NODE][3*c+:3],left_count[3*c+:3]);end
                assign prefix[2*NODE][3*c+:3]=a;assign prefix[2*NODE+1][3*c+:3]=b;
            end
        end
    end
    neon_vector_delay #(.WIDTH(1024),.DEPTH(12)) align_keys(clk,keys,delayed_keys);
    wire [3:0] row_key[0:255];wire [2:0] rank[0:255];
    for(genvar i=0;i<256;i=i+1) begin : within_group
        localparam START=(i/8)*8;
        wire [3:0] key=delayed_keys[4*i+:4];
        wire [7:0] earlier;
        for(genvar j=0;j<8;j=j+1)
            assign earlier[j]=(START+j<i) && delayed_keys[4*(START+j)+:4]==key;
        reg [3:0] key_q;reg [2:0] order_q;
        always @(posedge clk) begin
            key_q<=key;order_q<=sum6(prefix[32+i/8][3*key+:3],count6(earlier));
        end
        assign row_key[i]=key_q;assign rank[i]=order_q;
    end
    for(genvar slot=0;slot<6;slot=slot+1) begin : select_slot
        wire [11:0] records[0:255];
        for(genvar i=0;i<256;i=i+1) assign records[i]=rank[i]==slot?{row_key[i],i[7:0]}:12'd0;
        for(genvar bitnum=0;bitnum<12;bitnum=bitnum+1) begin : gather
            wire [255:0] terms;
            for(genvar i=0;i<256;i=i+1) assign terms[i]=records[i][bitnum];
            reg q;always @(posedge clk) q<=|terms;
            assign ordered[slot*13+bitnum]=q;
        end
        assign ordered[slot*13+12]=0;
    end
endmodule

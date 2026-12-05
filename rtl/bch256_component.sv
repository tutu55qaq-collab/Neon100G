// Extended BCH(256,239) hard component. One complete word enters per clock.
module neon_bch256_component(
    input wire clk,rst,in_valid,input wire [255:0] received,
    output reg out_valid,output reg [1:0] status,output reg [255:0] corrected
);
    function automatic [7:0] xtime(input [7:0] a);
        xtime=(a<<1)^(a[7]?8'h1d:8'h00);
    endfunction
    function automatic [255:0] parity_mask(input integer bit_no);
        reg [7:0] a,c;
        begin
            a=1; c=1; parity_mask=0;
            for(integer i=0;i<255;i=i+1) begin
                if(bit_no<8) parity_mask[i]=a[bit_no];
                else if(bit_no<16) parity_mask[i]=c[bit_no-8];
                else parity_mask[i]=1;
                a=xtime(a); c=xtime(xtime(xtime(c)));
            end
            parity_mask[255]=(bit_no==16);
        end
    endfunction
    reg [16:0] syndrome;
    for(genvar k=0;k<17;k=k+1) begin : syndrome_bits
        localparam [255:0] MASK=parity_mask(k);
        reg [15:0] partial;
        for(genvar g=0;g<16;g=g+1) begin : partitions
            always @(posedge clk) partial[g]<=^(received[g*16+:16]&MASK[g*16+:16]);
        end
        always @(posedge clk) syndrome[k]<=^partial;
    end
    reg [1:0] syndrome_valid;
    reg [255:0] delayed[0:5];
    wire located;
    wire [1:0] kind;
    wire [7:0] first,second;
    neon_bch256_locator roots(clk,rst,syndrome_valid[1],syndrome[7:0],syndrome[15:8],
                              syndrome[16],located,kind,first,second);
    always @(posedge clk) begin
        delayed[0]<=received;
        for(integer s=1;s<6;s=s+1) delayed[s]<=delayed[s-1];
        if(rst) begin syndrome_valid<=0; out_valid<=0; end
        else begin syndrome_valid<={syndrome_valid[0],in_valid}; out_valid<=located; end
        status<=kind;
        corrected<=delayed[5]^(kind[1]?(256'd1<<first):0)^(kind==3?(256'd1<<second):0);
    end
endmodule

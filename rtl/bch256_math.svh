// GF(2^8), primitive 0x11d. These functions also build constant parity-check masks.
function automatic [7:0] neon_times_x(input [7:0] x);
    neon_times_x={x[6:0],1'b0}^(x[7]?8'h1d:8'h00);
endfunction
function automatic [16:0] neon_tag(input integer position);
    reg [7:0] a,c;
    begin
        a=1; c=1;
        for(integer j=0;j<position;j=j+1) begin
            a=neon_times_x(a); c=neon_times_x(neon_times_x(neon_times_x(c)));
        end
        neon_tag=position==255 ? 17'h10000 : {1'b1,c,a};
    end
endfunction
function automatic [255:0] neon_check_mask(input integer bit_no);
    reg [16:0] tag;
    begin
        for(integer j=0;j<256;j=j+1) begin
            tag=neon_tag(j); neon_check_mask[j]=tag[bit_no];
        end
    end
endfunction

module neon_qc267_verdict #(parameter SNAP=737,GROUPS=12)(
    input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [1007:0] history,input wire [65535:0] natural0,natural1,natural2,
    output wire [2:0] inner_zero,outer_zero,scan_valid,output wire [47:0] scan_tags,
    output wire [5:0] scan_group,output wire [3068:0] scan_hard);
    wire [62:0] owner,following;wire [6:0] position,next_position;
    neon_qc267_layer_control #(.OFFSET(SNAP)) cohort(phase,visit_index,history,owner,following,position,next_position);
    wire [3:0] batch=visit_index-SNAP/84-(phase<SNAP%84);
    wire [3:0] due=visit_index-(GROUPS-1);
    wire [65535:0] natural[0:2];
    assign natural[0]=natural0;assign natural[1]=natural1;assign natural[2]=natural2;
    assign scan_group=position>=1 && position<=57 ? position-1'b1 : 0;
    assign scan_tags=owner[6+:48];
    reg [2:0] qc_result[0:15],bch_result[0:15];
    assign inner_zero=qc_result[due];assign outer_zero=bch_result[due];
    for(genvar j=0;j<3;j=j+1) begin : word
        wire [58310:0] interleaved;
        for(genvar k=0;k<58112;k=k+1) begin : outer_position
            assign interleaved[k]=natural[j][(257*k)%58112];
        end
        assign interleaved[58310:58112]=0;
        wire [1022:0] group_bits=interleaved[1023*scan_group+:1023];
        assign scan_hard[1023*j+:1023]=group_bits;
        assign scan_valid[j]=!rst && position>=1 && position<=57 && owner[j];
        wire pv,pl,bad;reg any_bad;
        neon_qc_outer_probe probe(clk,rst,scan_valid[j],scan_group==56,group_bits,pv,pl,bad);
        always @(posedge clk) begin
            if(rst || position==1) any_bad<=0;
            else if(pv) any_bad<=any_bad || bad;
            if(pv && pl) bch_result[batch][j]<=!(any_bad || bad);
        end
    end
    wire [1:0] slot=position<=20 ? 0 : position<=40 ? 1 : 2;
    wire [6:0] ordinal=position-(slot==0 ? 0 : slot==1 ? 20 : 40);
    wire start=ordinal==1,enable=ordinal>=2 && ordinal<=16;
    wire [2:0] slice=ordinal-2;
    wire [8191:0] signs;
    for(genvar c=0;c<256;c=c+1) begin : stream
        wire [255:0] block=slot==0 ? natural0[256*c+:256] :
                           slot==1 ? natural1[256*c+:256] : natural2[256*c+:256];
        assign signs[32*c+:32]=block[32*slice+:32];
    end
    wire finished,nonzero;
    neon_qc267_syndrome check_syndrome(clk,rst,start,enable,signs,finished,nonzero);
    always @(posedge clk) if(finished) qc_result[batch][slot]<=!nonzero;
endmodule

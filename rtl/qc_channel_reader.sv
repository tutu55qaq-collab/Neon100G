// Four neighboring UltraRAM banks service one 256-bit stripe with a shared
// row address. Each group has one descriptor ROM read per issued stripe.
// Descriptors contain only the static QC lift order, never a received value.
module neon_qc_read_group #(parameter BANK=0,WINDOW=150)(
    input wire clk,rst,input wire [15:0] now,granted,input wire [1:0] grants,
    input wire [2:0] grant_bank,input wire [10:0] grant_row,input wire [25:0] written,
    input wire release_slot,input wire [15:0] retiring,
    output wire issue,output wire [10:0] address,output wire [15:0] issued_tag,
    output wire [9:0] issued_index,output wire can_release,output reg invalid_reuse
);
    `include "qc_channel_program.svh"
    (* rom_style="distributed" *) reg [19:0] program_rom[0:1023];
    initial $readmemh("channel-program.mem",program_rom);
    function automatic [2:0] residue(input [2:0] origin);
        residue=BANK>=origin ? BANK-origin : BANK+7-origin;
    endfunction
    function automatic [9:0] stripe_index(input [2:0] r,input [7:0] k);
        stripe_index=7*k+r;
    endfunction
    // Descriptor bits are {last in list, first use clock, natural bank row}.
    reg [15:0] prefix_tag;
    reg [2:0] prefix_bank;
    reg [10:0] prefix_row;
    reg [19:0] prefix;
    reg [9:0] prefix_next;
    wire [9:0] prefix_index=stripe_index(residue(prefix_bank),prefix[7:0]);
    wire signed [15:0] arrived_words=written[25:10]-prefix_tag;
    wire signed [15:0] ahead_of_grant=prefix_tag-(granted+{14'd0,grants});
    wire prefix_ready=ahead_of_grant<3 && (arrived_words>0 || (arrived_words==0 && prefix_index<written[9:0]));
    wire [2:0] following_bank=prefix_bank>=5 ? prefix_bank-5 : prefix_bank+2;

    reg [15:0] live,finished;
    reg [15:0] tags[0:15],origin[0:15],due[0:15];
    reg [10:0] base[0:15];
    reg [2:0] bank_residue[0:15];
    reg [19:0] current[0:15];
    reg [9:0] cursor[0:15];
    // A comparison uses modulo time. A retained receiver word spans far
    // fewer than 32768 clocks. Sixteen physical word slots bound tag age.
    wire [25:0] tree[1:31];
    for(genvar k=0;k<16;k=k+1)
        assign tree[16+k]={live[k],due[k],tags[k][4:0],k[3:0]};
    for(genvar k=1;k<16;k=k+1) begin : earlier
        wire [25:0] a=tree[2*k],b=tree[2*k+1];
        wire signed [15:0] time_delta=a[24:9]-b[24:9];
        wire signed [4:0] tag_delta=a[8:4]-b[8:4];
        assign tree[k]=a[25] && (!b[25] || time_delta<0 || (time_delta==0 && tag_delta<=0)) ? a : b;
    end
    wire [3:0] selected=tree[1][3:0];
    wire signed [15:0] remaining=tree[1][24:9]-now;
    wire tail_ready=tree[1][25] && remaining<=WINDOW;
    assign issue=!rst && (prefix_ready || tail_ready);
    assign address=prefix_ready ? prefix_row+(BANK<prefix_bank)+prefix[7:0] : base[selected]+current[selected][7:0];
    assign issued_tag=prefix_ready ? prefix_tag : tags[selected];
    assign issued_index=prefix_ready ? prefix_index : stripe_index(bank_residue[selected],current[selected][7:0]);
    wire [19:0] following=program_rom[prefix_ready?prefix_next:cursor[selected]];
    wire [15:0] next_due=origin[selected]+following[18:8]-3;
    wire signed [15:0] prefix_distance=prefix_tag-retiring;
    assign can_release=finished[retiring[3:0]] && prefix_distance>0;
    wire [15:0] new_tag[0:2];
    wire [2:0] new_residue[0:2];
    wire [10:0] new_row[0:2];
    for(genvar j=0;j<3;j=j+1) begin : origins
        wire [3:0] b=grant_bank+2*j;
        wire [2:0] wrapped=b>=7 ? b-7 : b;
        assign new_residue[j]=residue(wrapped);
        assign new_row[j]=grant_row+146*j+(b>=7)+(BANK<wrapped);
        assign new_tag[j]=granted+j;
    end
    always @(posedge clk) begin
        if(rst) begin
            prefix_tag<=0;prefix_bank<=0;prefix_row<=0;live<=0;finished<=0;invalid_reuse<=0;
            prefix<=first_prefix(BANK);prefix_next<=prefix_pointer(BANK);
        end else begin
            if(release_slot) finished[retiring[3:0]]<=0;
            if(issue && prefix_ready) begin
                if(prefix[19]) begin
                    prefix_tag<=prefix_tag+1'b1;prefix_bank<=following_bank;prefix_row<=prefix_row+146+(prefix_bank>=5);
                    prefix<=first_prefix(residue(following_bank));prefix_next<=prefix_pointer(residue(following_bank));
                end else begin prefix<=following;prefix_next<=prefix_next+1'b1;end
            end else if(issue) begin
                if(current[selected][19]) begin live[selected]<=0;finished[selected]<=1;end
                else begin current[selected]<=following;due[selected]<=next_due;cursor[selected]<=cursor[selected]+1'b1;end
            end
            for(integer j=0;j<3;j=j+1) if(j<grants) begin
                if(live[new_tag[j][3:0]] || finished[new_tag[j][3:0]]) invalid_reuse<=1;
                live[new_tag[j][3:0]]<=1;
                tags[new_tag[j][3:0]]<=new_tag[j];origin[new_tag[j][3:0]]<=now;
                base[new_tag[j][3:0]]<=new_row[j];bank_residue[new_tag[j][3:0]]<=new_residue[j];
                current[new_tag[j][3:0]]<=first_tail(new_residue[j]);
                due[new_tag[j][3:0]]<=now+first_tail_clock(new_residue[j])-3;
                cursor[new_tag[j][3:0]]<=tail_pointer(new_residue[j]);
            end
        end
    end
endmodule

module neon_qc_channel_reader(
    input wire clk,rst,in_valid,input wire [4:0] in_chunks,input wire [1791:0] in_data,
    output wire in_ready,input wire [1:0] grants,output wire [6:0] issues,
    output wire [76:0] rows,output wire [111:0] tags,output wire [69:0] indices,
    output wire [27:0] returned,output wire [1791:0] values,output wire released,output wire error
);
    reg [15:0] clock_count,granted,retired;
    reg [10:0] grant_row;
    reg [2:0] grant_bank;
    wire [3:0] after_bank={1'b0,grant_bank}+{1'b0,grants,1'b0};
    reg [25:0] written;
    wire [4:0] push;
    wire [1791:0] reordered;
    wire accept,bad_release;
    neon_qc_column_reorder permutation(clk,rst,in_valid,in_chunks,in_data,in_ready,accept,push,reordered);
    wire [6:0] finished,fault;
    wire [27:0] read_mask;
    wire [307:0] read_rows;
    for(genvar b=0;b<7;b=b+1) begin : group
        neon_qc_read_group #(.BANK(b)) reader(clk,rst,clock_count,granted,grants,grant_bank,grant_row,written,
            released,retired,issues[b],rows[11*b+:11],tags[16*b+:16],indices[10*b+:10],finished[b],fault[b]);
        assign read_mask[4*b+:4]={4{issues[b]}};
        assign read_rows[44*b+:44]={4{rows[11*b+:11]}};
    end
    assign released=!rst && (&finished);
    assign error=bad_release || (|fault);
    neon_qc_cyclic_channel ring(clk,rst,|push,push,reordered,accept,{3'd0,released},read_mask,read_rows,returned,values,bad_release);
    always @(posedge clk) begin
        if(rst) begin clock_count<=0;granted<=0;retired<=0;grant_bank<=0;grant_row<=0;written<=0;end
        else begin
            clock_count<=clock_count+1'b1;granted<=granted+grants;retired<=retired+released;
            grant_bank<=after_bank>=7 ? after_bank-7 : after_bank;
            case(grants)
                1: grant_row<=grant_row+146+(after_bank>=7);
                2: grant_row<=grant_row+292+(after_bank>=7);
                3: grant_row<=grant_row+438+(after_bank>=7);
            endcase
            if(accept) written<=written+push[4:2];
        end
    end
endmodule

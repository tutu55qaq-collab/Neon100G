// Every six consecutive check clocks contribute eighteen ordinary lifts to
// one bank. Read the fourteen banks of a stripe at one column address.
module neon_qc267_sign_store(input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [7742:0] signs,input wire [239:0] ticket_history,input wire request,
    input wire [1:0] read_lane,input wire [3:0] read_slot,input wire [6:0] read_pair,
    output wire valid,output wire [511:0] natural_bits);
    neon_qc267_capture storage(clk,rst,phase,visit_index,signs,ticket_history,request,
        read_lane,read_slot,read_pair,valid,natural_bits,48'd0,);
endmodule

module neon_qc267_capture(input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [7742:0] signs,input wire [239:0] ticket_history,input wire request,
    input wire [1:0] read_lane,input wire [3:0] read_slot,input wire [6:0] read_pair,
    output wire valid,output wire [511:0] natural_bits,input wire [47:0] sixth_history,
    output wire [1739:0] probe_write);
    `include "rtl/qc267_sign_layout.svh"
    reg [6:0] p1,p2,p3;
    reg [7:0] v;reg [1:0] lane_q;reg stripe_q;
    always @(posedge clk) begin
        p1<=phase;p2<=p1;p3<=p2;lane_q<=read_lane;stripe_q<=read_pair[0];
        if(rst) v<=0;else v<={v[6:0],request};
    end
    wire [14:0] history[0:15];
    for(genvar h=0;h<16;h=h+1) begin
        wire [3:0] at=visit_index-h;
        assign history[h]=ticket_history[15*at+:15];
    end
    wire [9:0] ra={read_slot,read_pair[6:1]};
    wire [251:0] chunks[0:3];wire [3:0] extras[0:3];
    for(genvar stripe=0;stripe<4;stripe=stripe+1) begin : stripe_memory
        wire [8:0] network[0:4][0:83];
        wire [11:0] specials[0:63];
        for(genvar site=0;site<84;site=site+1) begin : input_site
            if(site<64) begin : used
                localparam C=4*site+stripe,D=sign_alignment(C),BASE=sign_origin(C);
                wire [8:0] pin;
                for(genvar role=0;role<3;role=role+1) assign pin[3*role+:3]=signs[3*sign_pin(C,role)+:3];
                if(D==0) assign network[0][site]=pin;
                else begin
                    reg [8:0] delay[0:D-1];
                    always @(posedge clk) begin delay[0]<=pin;for(integer j=1;j<D;j=j+1) delay[j]<=delay[j-1];end
                    assign network[0][site]=delay[D-1];
                end
                wire [2:0] extra=signs[3*sign_pin(C,3)+:3];
                reg [8:0] previous;reg [11:0] full_column;
                for(genvar q=0;q<3;q=q+1) always @(posedge clk) if(phase==(BASE+20+21*q)%84) previous[3*q+:3]<=extra;
                always @(posedge clk) if(phase==(BASE+83)%84) full_column<={extra,previous};
                assign specials[site]=full_column;
            end else assign network[0][site]=0;
            for(genvar s=0;s<4;s=s+1) begin : shift
                localparam STEP=1<<(2*s);
                wire [7:0] turn;
                if(s==0) assign turn={1'b0,phase};
                if(s==1) assign turn={1'b0,p1};
                if(s==2) assign turn={1'b0,p2};
                if(s==3) assign turn={1'b0,p3};
                reg [8:0] moved;
                always @(posedge clk) case(turn[2*s+:2])
                    0:moved<=network[s][site];
                    1:moved<=network[s][(site+252-STEP)%84];
                    2:moved<=network[s][(site+252-2*STEP)%84];
                    3:moved<=network[s][(site+252-3*STEP)%84];
                endcase
                assign network[s+1][site]=moved;
            end
        end
        wire [8:0] taps[0:83];
        for(genvar s=0;s<84;s=s+1) begin : return_delay
            localparam D=(6-s%6)%6;
            if(D==0) assign taps[s]=network[4][s];
            else begin
                reg [8:0] hold[0:D-1];
                always @(posedge clk) begin hold[0]<=network[4][s];for(integer j=1;j<D;j=j+1) hold[j]<=hold[j-1];end
                assign taps[s]=hold[D-1];
            end
        end
        for(genvar b=0;b<14;b=b+1) begin : normal_bank
            wire [10:0] loc=sign_location(stripe,b,phase);
            wire [14:0] ctx=history[loc[9:6]];
            wire [17:0] outputs[0:2],bank_data[0:2];
            for(genvar lane=0;lane<3;lane=lane+1) begin : slot_memory
                wire [17:0] data;
                for(genvar j=0;j<18;j=j+1) assign data[j]=taps[(6*b+84-(5-j/3))%84][3*(j%3)+lane];
                assign bank_data[lane]=data;
                wire we=!rst && loc[10] && ctx[lane];
                wire [9:0] wa={ctx[3+4*lane+:4],loc[5:0]};
                reg [17:0] q;
                if(3*(14*stripe+b)+lane<32) begin : ultra
                    (* ram_style="ultra" *) reg [17:0] mem[0:1023];
                    always @(posedge clk) begin if(we) mem[wa]<=data;if(request) q<=mem[ra];end
                end else begin : blockmem
                    (* ram_style="block" *) reg [17:0] mem[0:1023];
                    always @(posedge clk) begin if(we) mem[wa]<=data;if(request) q<=mem[ra];end
                end
                assign outputs[lane]=q;
            end
            assign chunks[stripe][18*b+:18]=outputs[lane_q];
            wire [3:0] batch=visit_index-loc[9:6];
            wire [2:0] sixth=sixth_history[3*batch+:3];
            wire [17:0] selected=sixth[0]?bank_data[0]:sixth[1]?bank_data[1]:bank_data[2];
            assign probe_write[29*(14*stripe+b)+:29]={!rst && loc[10] && (|sixth),batch,loc[5:0],selected};
        end
        wire [10:0] helper=sign_helper(stripe,phase);
        wire [14:0] helper_ctx=history[helper[9:6]];
        wire [11:0] helper_data=specials[helper[5:0]];
        wire [3:0] helper_results[0:2],helper_value[0:2];
        for(genvar lane=0;lane<3;lane=lane+1) begin : helper_memory
            (* ram_style="block" *) reg [3:0] mem[0:1023];reg [3:0] q;
            wire [9:0] wa={helper_ctx[3+4*lane+:4],helper[5:0]};
            assign helper_value[lane]={helper_data[9+lane],helper_data[6+lane],helper_data[3+lane],helper_data[lane]};
            always @(posedge clk) begin
                if(!rst && helper[10] && helper_ctx[lane]) mem[wa]<=helper_value[lane];
                if(request) q<=mem[ra];
            end
            assign helper_results[lane]=q;
        end
        assign extras[stripe]=helper_results[lane_q];
        wire [3:0] hb=visit_index-helper[9:6];
        wire [2:0] hs=sixth_history[3*hb+:3];
        wire [3:0] hd=hs[0]?helper_value[0]:hs[1]?helper_value[1]:helper_value[2];
        assign probe_write[29*(56+stripe)+:29]={!rst && helper[10] && (|hs),hb,helper[5:0],14'd0,hd};
    end
    for(genvar side=0;side<2;side=side+1) begin : column_output
        wire [11:0] desc=sign_orientation({read_pair,side[0]});
        neon_qc267_unlift #(.MULT(MULT)) unpack(clk,desc,stripe_q?chunks[2+side]:chunks[side],
            stripe_q?extras[2+side]:extras[side],natural_bits[256*side+:256]);
    end
    assign valid=v[7];
endmodule

module neon_qc267_unlift #(parameter MULT=211)(input wire clk,input wire [11:0] desc,
    input wire [251:0] chunks,input wire [3:0] extras,output wire [255:0] natural_bits);
        reg [11:0] a,b,c;reg [7:0] orientation[0:3];
        reg [3:0] special0,special1,special2;
        reg [251:0] selected;
        always @(posedge clk) begin
            a<=desc;b<=a;c<=b;
            selected<=chunks;
            special0<=extras;special1<=special0;special2<=special1;
            orientation[0]<=c[7:0];
            for(integer j=1;j<4;j=j+1) orientation[j]<=orientation[j-1];
        end
        wire [251:0] group[0:2];assign group[0]=selected;
        for(genvar s=0;s<2;s=s+1) for(genvar n=0;n<14;n=n+1) begin : order_groups
            localparam STEP=1<<(2*s);
            wire [3:0] offset;
            if(s==0) assign offset=b[11:8];else assign offset=c[11:8];
            reg [17:0] moved;
            always @(posedge clk) case(offset[2*s+:2])
                0:moved<=group[s][18*n+:18];
                1:moved<=group[s][18*((n+STEP)%14)+:18];
                2:moved<=group[s][18*((n+2*STEP)%14)+:18];
                3:moved<=group[s][18*((n+3*STEP)%14)+:18];
            endcase
            assign group[s+1][18*n+:18]=moved;
        end
        wire [255:0] lifted[0:4];
        for(genvar i=0;i<256;i=i+1) begin : unlift
            if(i%64==63) assign lifted[0][i]=special2[i/64];
            else assign lifted[0][i]=group[2][i-i/64];
            for(genvar s=0;s<4;s=s+1) begin : shift
                localparam STEP=1<<(2*s);
                reg moved;
                always @(posedge clk) case(orientation[s][2*s+:2])
                    0:moved<=lifted[s][i];
                    1:moved<=lifted[s][(i+STEP)%256];
                    2:moved<=lifted[s][(i+2*STEP)%256];
                    3:moved<=lifted[s][(i+3*STEP)%256];
                endcase
                assign lifted[s+1][i]=moved;
            end
            assign natural_bits[i]=lifted[4][(MULT*i)%256];
        end
endmodule

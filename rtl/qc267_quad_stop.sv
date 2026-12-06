// Accumulate all 29 rows and four lifts on each of the 64 enabled clocks.
// Each lane has its own verdict, tagged with the visit that emitted its signs.
module neon_qc267_quad_stop #(parameter FIRST=719,LAST=801,GROUPS=10)(
    input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire enable,input wire [347:0] checks,output wire [2:0] inner_zero);
    reg [2:0] row_bad[0:28],group_bad[0:4];
    for(genvar r=0;r<29;r=r+1) begin : rows
        always @(posedge clk) row_bad[r]<=checks[12*r+:3] | checks[12*r+3+:3] |
            checks[12*r+6+:3] | checks[12*r+9+:3];
    end
    for(genvar g=0;g<5;g=g+1) begin : groups
        wire [2:0] sixth;
        if(g==4) assign sixth=0;else assign sixth=row_bad[6*g+5];
        always @(posedge clk) group_bad[g]<=row_bad[6*g] | row_bad[6*g+1] |
            row_bad[6*g+2] | row_bad[6*g+3] | row_bad[6*g+4] | sixth;
    end
    wire [2:0] current_bad=group_bad[0] | group_bad[1] | group_bad[2] | group_bad[3] | group_bad[4];
    reg [1:0] valid_q,first_q,last_q;
    reg [3:0] batch_a,batch_b;
    reg [2:0] accumulated,result[0:15];
    wire [3:0] due=visit_index-(GROUPS-1);
    assign inner_zero=result[due];
    always @(posedge clk) begin
        if(rst) begin
            valid_q<=0;first_q<=0;last_q<=0;accumulated<=0;
            for(integer i=0;i<16;i=i+1) result[i]<=0;
        end else begin
            valid_q<={valid_q[0],enable};
            first_q<={first_q[0],phase==FIRST%84};
            last_q<={last_q[0],phase==LAST%84};
            batch_a<=visit_index-LAST/84;batch_b<=batch_a;
            if(valid_q[1]) begin
                accumulated<=first_q[1] ? current_bad : accumulated | current_bad;
                if(last_q[1]) result[batch_b]<=~(accumulated | current_bad);
            end
        end
    end
endmodule

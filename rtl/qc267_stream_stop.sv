// The three ordinary lifts are present at every clock. Lift three is
// present only on the last clock of each 21-clock quarter.
module neon_qc267_stream_stop #(parameter OFFSET=740,GROUPS=12)(
    input wire clk,rst,input wire [6:0] phase,input wire [3:0] visit_index,
    input wire [347:0] checks,output wire [2:0] inner_zero);
    localparam FIRST=OFFSET%84,LAST=(OFFSET+83)%84;
    localparam EXTRA=(OFFSET+20)%21;
    wire fourth=phase==EXTRA || phase==EXTRA+21 || phase==EXTRA+42 || phase==EXTRA+63;
    reg [2:0] row_bad[0:28],local_bad[0:4];
    for(genvar r=0;r<29;r=r+1) begin : row
        always @(posedge clk) row_bad[r]<=checks[12*r+:3] | checks[12*r+3+:3] |
            checks[12*r+6+:3] | (checks[12*r+9+:3] & {3{fourth}});
    end
    for(genvar g=0;g<5;g=g+1) begin : reduce_rows
        wire [2:0] last_row;
        if(g==4) assign last_row=0;
        else assign last_row=row_bad[6*g+5];
        always @(posedge clk) local_bad[g]<=row_bad[6*g] | row_bad[6*g+1] |
            row_bad[6*g+2] | row_bad[6*g+3] | row_bad[6*g+4] | last_row;
    end
    wire [2:0] current_bad=local_bad[0] | local_bad[1] | local_bad[2] | local_bad[3] | local_bad[4];
    reg [1:0] first_q,last_q;
    reg [3:0] tag_a,tag_b;
    reg [2:0] accumulated,result[0:15];
    wire [3:0] due=visit_index-(GROUPS-1);
    assign inner_zero=result[due];
    always @(posedge clk) begin
        if(rst) begin first_q<=0;last_q<=0;accumulated<=0;end
        else begin
            first_q<={first_q[0],phase==FIRST};last_q<={last_q[0],phase==LAST};
            tag_a<=visit_index-(OFFSET+83)/84;tag_b<=tag_a;
            accumulated<=first_q[1] ? current_bad : accumulated | current_bad;
            if(last_q[1]) result[tag_b]<=~(accumulated | current_bad);
        end
    end
endmodule

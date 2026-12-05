// Primitive BCH(1023,1003), t=2. Status 0/1/2/3 means invalid/clean/single/pair.
// The shortened last constituent omits high positions from the mother word.
module neon_qc_outer_locator(
    input wire clk,rst,in_valid,input wire [9:0] s1,s3,input wire shortened,
    output reg out_valid,output reg [1:0] status,output reg [9:0] first,second
);
    reg [19:0] logarithms[0:1023];
    reg [20:0] roots[0:1023];
    initial begin
        $readmemh("rtl/qc_outer_log.mem",logarithms);
        $readmemh("rtl/qc_outer_roots.mem",roots);
    end
    function automatic [9:0] add_log(input [9:0] a,b);
        reg [10:0] s;
        begin s={1'b0,a}+{1'b0,b};add_log=s>=1023?s-1023:s;end
    endfunction
    function automatic [9:0] sub_log(input [9:0] a,b);
        reg [10:0] d;
        begin d={1'b0,a}-{1'b0,b};sub_log=d[9:0]-d[10];end
    endfunction
    reg [19:0] a;reg [9:0] b,base2,base3,ratio;
    reg [2:0] flags1,flags2,flags3,v;
    reg single3;reg [20:0] pair;
    wire [9:0] root_a=add_log(base3,pair[19:10]),root_b=add_log(base3,pair[9:0]);
    always @(posedge clk) begin
        a<=logarithms[s1];b<=logarithms[s3][9:0];flags1<={shortened,s1==0,s3==0};
        ratio<=flags1[0]?10'd1023:sub_log(b,a[19:10]);base2<=a[9:0];flags2<=flags1;
        pair<=roots[ratio];single3<=ratio==0;base3<=base2;flags3<=flags2;
        status<=0;first<=0;second<=0;
        if(flags3[1]) begin
            if(flags3[0]) status<=1;
        end else if(single3) begin
            if(!flags3[2] || base3<824) begin status<=2;first<=base3;end
        end else if(pair[20] && (!flags3[2] || (root_a<824 && root_b<824))) begin
            status<=3;first<=root_a;second<=root_b;
        end
        if(rst) begin v<=0;out_valid<=0;end
        else begin v<={v[1:0],in_valid};out_valid<=v[2];end
    end
endmodule

// Hold each decoded word until all 57 outer syndromes have a correction verdict.
// The first 20 bits of each constituent are parity. The information RAM contains
// 56*1003 + 804 usable bits. Uncorrectable constituents preserve their decisions.
module neon_qc_outer_word(
    input wire clk,rst,input wire hard_valid,hard_bit,output wire hard_ready,
    output reg info_valid,input wire info_ready,output wire info_bit,output reg info_last,
    output reg word_ok
);
    localparam COLLECT=0,WAIT_LOCATOR=1,EMIT=2,DRAIN=3;
    reg [1:0] phase;
    reg [5:0] group_number,returned;
    reg [9:0] position,s1,s3,power1,power3;
    reg [15:0] address;
    wire final_position=group_number==56?position==823:position==1022;
    wire [9:0] next_s1=s1^(hard_bit?power1:10'd0),next_s3=s3^(hard_bit?power3:10'd0);
    function automatic [9:0] times_x(input [9:0] value);
        times_x={value[8:0],1'b0}^(value[9]?10'h009:10'h000);
    endfunction
    assign hard_ready=!rst && phase==COLLECT;
    wire take=hard_valid && hard_ready;
    wire locator_valid;wire [1:0] status;wire [9:0] first,second;
    neon_qc_outer_locator locate(clk,rst,take && final_position,next_s1,next_s3,
                                 group_number==56,locator_valid,status,first,second);
    (* ram_style="distributed" *) reg [21:0] fixes[0:56];
    wire [21:0] correction=fixes[group_number];
    (* ram_style="block" *) reg information[0:56971];
    reg q,flip,all_good;
    wire issue=phase==EMIT && (!info_valid || info_ready);
    assign info_bit=q^flip;
    always @(posedge clk) begin
        if(take && position>=20) information[address]<=hard_bit;
        if(locator_valid) fixes[returned]<={status,first,second};
        if(issue) begin
            q<=information[address];
            flip<=(correction[21] && position==correction[19:10]) ||
                  (correction[21:20]==3 && position==correction[9:0]);
        end
        if(rst) begin
            phase<=COLLECT;group_number<=0;returned<=0;position<=0;address<=0;
            s1<=0;s3<=0;power1<=1;power3<=1;all_good<=1;word_ok<=0;info_valid<=0;info_last<=0;
        end else begin
            if(info_valid && info_ready) info_valid<=0;
            if(take) begin
                if(position>=20) address<=address+1;
                if(final_position) begin
                    position<=0;group_number<=group_number+1;
                    s1<=0;s3<=0;power1<=1;power3<=1;
                    if(group_number==56) phase<=WAIT_LOCATOR;
                end else begin
                    position<=position+1;s1<=next_s1;s3<=next_s3;
                    power1<=times_x(power1);power3<=times_x(times_x(times_x(power3)));
                end
            end
            if(locator_valid) begin
                returned<=returned+1;all_good<=all_good && status!=0;
                if(returned==56) begin
                    phase<=EMIT;group_number<=0;position<=20;address<=0;
                    word_ok<=all_good && status!=0;
                end
            end
            if(issue) begin
                address<=address+1;info_valid<=1;info_last<=group_number==56 && final_position;
                if(final_position) begin
                    position<=20;group_number<=group_number+1;
                    if(group_number==56) phase<=DRAIN;
                end else position<=position+1;
            end
            if(phase==DRAIN && info_valid && info_ready) begin
                phase<=COLLECT;group_number<=0;position<=0;returned<=0;address<=0;all_good<=1;
            end
        end
    end
endmodule

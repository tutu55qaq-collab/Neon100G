`timescale 1ns/1ps
module tb_qc267_rank;
    reg clk=0;
    always #1.6 clk=~clk;
    reg [86:0] values=0;
    reg [10:0] child_a,child_b;
    wire [10:0] node,old_result,compact;
`ifdef QC267_CARRY_MERGE
    neon_qc267_carry_merge merge_node(child_a,child_b,node);
`else
    neon_qc267_min_merge merge_node(child_a,child_b,node);
`endif
    neon_qc267_rank_original original(clk,values,old_result);
    neon_qc267_rank_compact modified(clk,values,compact);
    reg [10:0] expected[0:2];
    integer nodes=0,vectors=0;
    reg [31:0] rng=32'h267012;
    initial begin
        for(integer a=0;a<8;a=a+1) for(integer b=a;b<8;b=b+1)
        for(integer c=0;c<8;c=c+1) for(integer d=c;d<8;d=d+1) begin
            integer first,second,index;
            first=a<c ? a : c;
            second=a<=c ? (b<c ? b : c) : (d<a ? d : a);
            index=a<=c ? 3 : 19;
            child_a={a[2:0],b[2:0],5'd3};child_b={c[2:0],d[2:0],5'd19};
            #0.01;
            if(node!=={first[2:0],second[2:0],index[4:0]}) $fatal(1,"minimum merge failed");
            nodes+=1;
        end
        @(negedge clk);
        for(integer n=0;n<65538;n=n+1) begin
            integer first,second,index,v;
            first=8;second=8;index=0;
            for(integer edge_no=0;edge_no<29;edge_no=edge_no+1) begin
                rng={rng[30:0],rng[31]^rng[21]^rng[1]^rng[0]};
                if(n<8) v=n;
                else if(n<240) v=edge_no==(n-8)%29 ? (n-8)/29 : 7;
                else v=rng[6:4];
                values[3*edge_no+:3]=v;
                if(v<first) begin second=first;first=v;index=edge_no;end
                else if(v<second) second=v;
            end
            expected[n%3]={first[2:0],second[2:0],index[4:0]};
            @(posedge clk);#0.2;
            if(n>=2) begin
                if(compact!==expected[(n-2)%3] || old_result!==compact) $fatal(1,"registered rank sample %0d",n-2);
                vectors+=1;
            end
            @(negedge clk);
        end
        $display("QC267_RANK_PASS nodes=%0d vectors=%0d",nodes,vectors);$finish;
    end
endmodule

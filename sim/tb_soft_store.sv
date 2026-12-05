`timescale 1ns/1ps
module tb_soft_store;
    reg clk=0,rst=1,we=0,re=0,wh=0,rh=0;
    reg [1:0] wc,rc,wctx,rctx;
    reg [7:0] wl=0,rl=0,wfl=0,rfl=0;
    reg [18431:0] wf;
    reg [8191:0] whalf;
    wire [18431:0] qf; wire [8191:0] qh; wire valid;
    neon_soft_store dut(clk,rst,we,re,wc,rc,wctx,rctx,
        {wfl,wl},{rfl,rl},wh,rh,wf,qf,whalf,qh,valid);
    always #1.6 clk=~clk;
    function automatic [7:0] cell_value(input integer epoch,r,c,lane);
        reg [31:0] v;
        begin
            v=(epoch*17+lane)*65536+r*256+c;
            v=(v^(v>>13))*32'h85ebca6b;
            v=(v^(v>>16))*32'hc2b2ae35;
            cell_value=v^(v>>16);
        end
    endfunction
    // Independent inverse of the bank mapping. Each value is address-, epoch- and lane-sensitive.
    function automatic [71:0] payload(input integer epoch,col,line_id,half,b,fold);
        integer r,c; reg [71:0] v;
        begin
            r=col ? (fold ? half*128+((line_id^b)&127) : line_id^b) : line_id;
            c=col ? line_id : (fold ? half*128+((line_id^b)&127) : line_id^b);
            v=0;
            for(integer lane=0;lane<(fold?8:9);lane=lane+1) v[8*lane+:8]=cell_value(epoch,r,c,lane);
            payload=v;
        end
    endfunction
    reg [18431:0] ef0,ef1,ef2,ef3; reg [8191:0] eh0,eh1,eh2,eh3;
    reg [3:0] expected_valid=0;
    integer reads=0,simultaneous=0,full_epoch;
    initial begin
        repeat(3) @(negedge clk);
        // Each full matrix turns after 256 clocks, each folded matrix after 512.
        // Concurrent reads and writes use distinct epochs and reverse orientation.
        for(integer epoch=0;epoch<=4;epoch=epoch+1) for(integer beat=0;beat<512;beat=beat+1) begin
            @(negedge clk); rst=0; we=epoch<4 || beat<256; re=epoch!=0;
            full_epoch=2*epoch+(beat>>8);
            wc={epoch[0],full_epoch[0]}; rc=wc; wctx=wc; rctx=~wctx;
            wl=beat; rl=beat; wfl=beat>>1; rfl=beat>>1; wh=beat&1; rh=beat&1;
            ef3=ef2;ef2=ef1;ef1=ef0;eh3=eh2;eh2=eh1;eh1=eh0;
            expected_valid={expected_valid[2:0],re};
            for(integer b=0;b<256;b=b+1) begin
                wf[72*b+:72]=payload(full_epoch,wc[0],wl,0,b,0);
                ef0[72*b+:72]=payload(full_epoch-1,rc[0],rl,0,b,0);
            end
            for(integer b=0;b<128;b=b+1) begin
                whalf[64*b+:64]=payload(epoch,wc[1],wfl,wh,b,1);
                eh0[64*b+:64]=payload(epoch-1,rc[1],rfl,rh,b,1);
            end
            @(posedge clk); #0.1;
            if(valid!==expected_valid[3] || (valid && (qf!==ef3 || qh!==eh3))) $fatal(1,"Transpose mismatch at %d/%d",epoch,beat);
            if(valid) reads+=1;
            if(re && we) simultaneous+=1;
        end
        repeat(3) begin
            @(negedge clk); re=0;we=0;ef3=ef2;ef2=ef1;ef1=ef0;eh3=eh2;eh2=eh1;eh1=eh0;
            @(posedge clk); #0.1;
            if(!valid || qf!==ef3 || qh!==eh3) $fatal(1,"Last reads");
            reads+=1;
        end
        $display("NEON_SOFT_STORE_PASS reads=%0d concurrent=%0d bits_per_direction=26624",reads,simultaneous);
        $finish;
    end
endmodule

`timescale 1ns/1ps
module tb_groups;
    reg clk=0;
    always #1.6 clk=~clk;
    reg rst=1, valid=0;
    reg [767:0] samples=0;
    reg [1535:0] fr[0:7], fi[0:7];
    reg [335:0] tr[0:7], ti[0:7];
    integer active_case=0;
    wire fd_valid, td_valid;
    wire [511:0] fd, td;
    neon_fde32_group fde(clk,rst,valid,samples,fr[active_case],fi[active_case],fd_valid,fd);
    neon_td7_group direct_fir(clk,rst,valid,samples,tr[active_case],ti[active_case],td_valid,td);

    reg q_rst=1, accept=0, fast=0, quota_done=0;
    wire [7:0] raw_count;
    wire [4:0] cursor;
    neon_sample_quota quota(clk,q_rst,accept,fast,raw_count,cursor);
    integer phase, offered, physical, seen;
    reg [24:0] phases_seen=0;
    initial begin
        phase=0; offered=0; physical=0; seen=0;
        repeat (2) @(negedge clk);
        for (integer i=0; i<1850; i=i+1) begin
            q_rst=0; accept=(i%13!=5); fast=(i%7!=3);
            #0.1;
            if (cursor!==phase[4:0] || raw_count!==(phase+32*(fast?112:100))/25)
                $fatal(1,"ADC cursor mismatch at beat %0d",i);
            if (accept) begin
                if (fast) phases_seen[phase]=1'b1;
                physical=physical+raw_count;
                offered=offered+(fast?112:100);
                phase=(phase+32*(fast?112:100))%25;
                seen=seen+1;
            end
            @(negedge clk);
        end
        if (phases_seen!={25{1'b1}} || 25*physical+phase!=32*offered)
            $fatal(1,"ADC quota conservation");
        $display("NEON_QUOTA accepted=%0d symbols=%0d samples_per_adc=%0d phases=25",seen,offered,physical);
        quota_done=1;
    end

    integer configs, vectors, count=0, n=0, got_td=0, got_fd=0, num_rst, num_valid, c, fields;
    reg [767:0] sample_word;
    reg [511:0] td_word, fd_word, expected_td[0:1023], expected_fd[0:1023];
    reg [52:0] v_history=0;
    initial begin
        configs=$fopen("coefficients.txt","r");
        vectors=$fopen("vectors.txt","r");
        if (!configs || !vectors) $fatal(1,"Missing vector files");
        while ($fscanf(configs,"%h %h %h %h",fr[count],fi[count],tr[count],ti[count])==4) count=count+1;
        if (count!=4) $fatal(1,"Expected four channel cases");
        while (!$feof(vectors)) begin
            fields=$fscanf(vectors,"%d %d %d %h %h %h",num_rst,num_valid,c,sample_word,td_word,fd_word);
            if (fields==6) begin
                @(negedge clk);
                rst=num_rst; valid=num_valid; active_case=c; samples=sample_word;
                if (rst && (n!=got_td || n!=got_fd)) $fatal(1,"Undrained coefficient change");
                if (valid) begin expected_td[n]=td_word; expected_fd[n]=fd_word; n=n+1; end
                @(posedge clk);
                #0.1;
                v_history=rst ? 0 : {v_history[51:0],valid};
                if (td_valid!==v_history[9] || fd_valid!==v_history[52]) $fatal(1,"Valid timing");
                if (td_valid) begin
                    if (td!==expected_td[got_td]) $fatal(1,"TD block %0d got %h expected %h",got_td,td,expected_td[got_td]);
                    got_td=got_td+1;
                end
                if (fd_valid) begin
                    if (fd!==expected_fd[got_fd]) $fatal(1,"FDE block %0d got %h expected %h",got_fd,fd,expected_fd[got_fd]);
                    got_fd=got_fd+1;
                end
            end else if (!$feof(vectors)) $fatal(1,"Malformed input vector");
        end
        $fclose(configs); $fclose(vectors);
        if (n==0 || got_td!=n || got_fd!=n) $fatal(1,"Output count");
        wait(quota_done);
        $display("NEON_XSIM_PASS accepted=%0d td=%0d fde=%0d",n,got_td,got_fd);
        $finish;
    end
endmodule

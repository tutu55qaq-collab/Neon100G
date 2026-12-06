// Bench adapter: gather actual sign pins at the last update of each
// systematic variable. The address map contains no hard bits or LLRs.
module qc_sample_terminal(input wire clk,rst,input wire [266:0] retired,input wire [46457:0] updated);
    reg [58111:0] hard_words[0:2];
    reg [463:0] address_list;
    integer map_file,app_file,output_file,hard_file,fields,at_tick,unit,slot;
    integer sampled=0,pushed=0,frames=0,decisions=0,bytes=0;
    reg in_valid=0;reg [1022:0] in_bits=0;wire in_ready;
    wire valid,last,decision,crc_ok,sequence_ok,fec_ok;wire [511:0] payload;wire [63:0] keep;
    neon_qc_parallel_payload #(.LOCAL_SHORT(1)) backend(clk,rst,64'h100000000,in_valid,in_bits,in_ready,
        valid,1'b1,payload,keep,last,decision,crc_ok,sequence_ok,fec_ok);
    task next_map;
        fields=$fscanf(map_file,"%d %d %d %h\n",at_tick,unit,slot,address_list);
        if(fields!=4 && !$feof(map_file)) $fatal(1,"invalid hard pin map");
    endtask
    initial begin
        map_file=$fopen("terminal-map.hex","r");app_file=$fopen("terminal-app.bin","rb");
        output_file=$fopen("physical-app.bin","wb");hard_file=$fopen("physical-outer.hex","w");
        if(!map_file || !app_file || !output_file || !hard_file) $fatal(1,"missing terminal fixture");
        next_map();
    end
    task sample(input integer tick);
        integer address;reg sign_bit;
        while(fields==4 && at_tick==tick) begin
            if(retired[3*unit+slot]!==1'b1) $fatal(1,"unretired hard sign at %0d",tick);
            for(integer e=0;e<29;e=e+1) begin
                address=address_list[16*e+:16];
                if(address>0) begin
                    sign_bit=updated[522*unit+18*e+6*slot+5];
                    if(address>58112 || hard_words[slot][address-1]!==1'bx || (sign_bit!==0 && sign_bit!==1))
                        $fatal(1,"invalid hard sign tick=%0d addr=%0d",tick,address);
                    hard_words[slot][address-1]=sign_bit;sampled+=1;
                end
            end
            next_map();
        end
    endtask
    function automatic [1022:0] constituent(input integer word_slot,group_index);
        reg [59134:0] padded;
        begin padded={1023'd0,hard_words[word_slot]};constituent=padded[1023*group_index+:1023];end
    endfunction
    always @(posedge clk) if(!rst) begin
        if(in_valid && in_ready) pushed+=1;
        if(decision) begin
            if({crc_ok,sequence_ok,fec_ok}!==3'b111) $fatal(1,"received-word BCH/sequence/CRC rejection");
            decisions+=1;
        end
        if(valid) begin
            for(integer j=0;j<64;j=j+1) if(keep[j]) begin
                if($fgetc(app_file)!=={24'd0,payload[8*j+:8]}) $fatal(1,"received payload byte %0d",bytes);
                $fwrite(output_file,"%c",payload[8*j+:8]);bytes+=1;
            end
            if(last) frames+=1;
        end
    end
    task finish_words;
        integer elapsed,word_slot;
        if(fields==4 || sampled!=174336) $fatal(1,"incomplete actual sign capture %0d",sampled);
        for(integer k=0;k<3;k=k+1) for(integer g=0;g<57;g=g+1)
            $fdisplay(hard_file,"%h",constituent(k,g));
        $fclose(hard_file);
        // The first two consecutive source words occupy lanes zero and two.
        // Lane one contains the separately recorded seventh-pass witness.
        for(integer k=0;k<2;k=k+1) for(integer g=0;g<57;g=g+1) begin
            word_slot=k==0?0:2;
            in_bits=constituent(word_slot,g);in_valid=1;
            @(posedge clk);while(!in_ready) @(posedge clk);
            @(negedge clk);
        end
        in_valid=0;elapsed=0;
        while(frames<4 && elapsed<1024) begin @(negedge clk);elapsed+=1;end
        if(pushed!=114 || frames!=4 || decisions!=4 || bytes!=14096 || $fgetc(app_file)!=-1)
            $fatal(1,"incomplete capture/BCH output %0d %0d %0d %0d",pushed,frames,decisions,bytes);
        $fclose(output_file);$fclose(app_file);$fclose(map_file);
        $display("NEON_CYCLIC_TERMINAL_PASS captured=%0d bch=%0d frames=%0d bytes=%0d",sampled,pushed,frames,bytes);
    endtask
endmodule

// One complete 28/29-edge lifted check per update clock. Every layer has at most
// one live column in each physical bank. A layer drains before its successor
// reads any posterior; first-iteration messages are zero without clearing RAM.
module neon_qc_layered_word #(parameter REGISTER_CHECK=0,SEVEN_PASSES=0)(
    input wire clk,rst,input wire in_valid,input wire signed [3:0] llr,output wire in_ready,
    output reg hard_valid,input wire hard_ready,output wire hard_bit,output reg hard_last,
    output reg [2:0] iterations
);
    localparam LOAD=0,VERIFY=1,VERIFY_DRAIN=2,UPDATE=3,UPDATE_DRAIN=4,SERIALIZE=5,LAST=6;
    reg [2:0] phase;
    reg [15:0] load_index,outer_index,inner_index;
    reg [4:0] layer;
    reg [7:0] z,write_z;
    wire verify=phase==VERIFY,update=phase==UPDATE;
    wire read_check=verify || update;
    wire issue_bit=phase==SERIALIZE && (!hard_valid || hard_ready);
    wire [16:0] next_inner={1'b0,inner_index}+17'd257;
    (* rom_style="distributed" *) reg [9:0] column_map[0:255];
    (* rom_style="distributed" *) reg [16:0] descriptors[0:1151];
    (* rom_style="distributed" *) reg [5:0] edge_banks[0:927];
    reg [4:0] degree[0:31];
    initial begin
        $readmemh("rtl/qc_column_bank.mem",column_map);
        $readmemh("rtl/qc_layer_banks.mem",descriptors);
        $readmemh("rtl/qc_edge_banks.mem",edge_banks);
        $readmemh("rtl/qc_degrees.mem",degree);
    end
    wire [9:0] io_column=column_map[phase==LOAD?load_index[15:8]:inner_index[15:8]];
    reg [5:0] bit_bank;
    wire [251:0] bank_outputs;
    assign hard_bit=bank_outputs[7*bit_bank+6];
    assign in_ready=!rst && phase==LOAD;
    wire push=in_ready && in_valid;

    reg read_valid,read_update,read_last,parity_bad;
    wire [202:0] operands,updated;
    wire [28:0] decisions;
    wire is_29=degree[layer]==29;
    for(genvar e=0;e<29;e=e+1) begin : edge_input
        wire [5:0] bank=edge_banks[e*32+layer];
        assign operands[7*e+:7]=bank_outputs[7*bank+:7];
        assign decisions[e]=(e<28 || is_29) && operands[7*e+6];
    end
    wire verify_valid,verify_last,syndrome_bit;
    if(REGISTER_CHECK) begin : local_parity
        reg [4:0] partial;
        reg [1:0] v,last;
        reg bit_q;
        for(genvar k=0;k<5;k=k+1) begin
            localparam integer WIDTH=k==4?5:6;
            always @(posedge clk) partial[k]<=^decisions[6*k+:WIDTH];
        end
        always @(posedge clk) begin
            bit_q<=^partial;
            if(rst) begin v<=0;last<=0;end
            else begin v<={v[0],read_valid && !read_update};last<={last[0],read_last};end
        end
        assign verify_valid=v[1];assign verify_last=last[1];assign syndrome_bit=bit_q;
    end else begin
        assign verify_valid=read_valid && !read_update;assign verify_last=read_last;assign syndrome_bit=^decisions;
    end
    wire check_failed=parity_bad || syndrome_bit;
    (* ram_style="block" *) reg [39:0] messages[0:7423];
    reg [39:0] previous;
    wire result_valid;
    wire [39:0] new_message;
    neon_qc_min_sum_lane check_lane(clk,rst,read_valid && read_update,is_29,operands,
                                    iterations==0?40'd0:previous,result_valid,updated,new_message);
    always @(posedge clk) begin
        if(update) previous<=messages[{layer,z}];
        if(result_valid) messages[{layer,write_z}]<=new_message;
    end
    for(genvar b=0;b<36;b=b+1) begin : posterior_bank
        wire [16:0] descriptor=descriptors[b*32+layer];
        wire [4:0] edge_number=descriptor[16:12];
        wire [3:0] slot=descriptor[11:8];
        wire [7:0] shift=descriptor[7:0];
        wire [7:0] read_position=shift+z,write_position=shift+write_z;
        wire external_write=push && io_column[9:4]==b;
        wire write_check=result_valid && edge_number<29;
        wire [11:0] ra=issue_bit?{io_column[3:0],inner_index[7:0]}:{slot,read_position};
        wire [11:0] wa=external_write?{io_column[3:0],load_index[7:0]}:{slot,write_position};
        wire [6:0] wd=external_write?{{3{llr[3]}},llr}:updated[7*edge_number+:7];
        // At most ten variable columns occupy any bank.
        (* ram_style="block" *) reg [6:0] mem[0:2559];
        reg [6:0] q;
        always @(posedge clk) begin
            if((read_check && edge_number<29) || (issue_bit && io_column[9:4]==b)) q<=mem[ra];
            if(external_write || write_check) mem[wa]<=wd;
        end
        assign bank_outputs[7*b+:7]=q;
    end
    always @(posedge clk) begin
        if(rst) begin
            phase<=LOAD;load_index<=0;layer<=0;z<=0;write_z<=0;iterations<=0;
            read_valid<=0;read_update<=0;read_last<=0;parity_bad<=0;
            hard_valid<=0;hard_last<=0;outer_index<=0;inner_index<=0;
        end else begin
            read_valid<=read_check;read_update<=update;read_last<=z==255;
            if(hard_valid && hard_ready) hard_valid<=0;
            if(push) begin
                load_index<=load_index+1;
                if(load_index==65535) begin
                    layer<=0;z<=0;parity_bad<=0;phase<=VERIFY;iterations<=0;
                end
            end
            if(read_check) begin
                z<=z+1;
                if(z==255) phase<=update?UPDATE_DRAIN:VERIFY_DRAIN;
            end
            if(verify_valid) begin
                parity_bad<=check_failed;
                if(verify_last) begin
                    parity_bad<=0;
                    if(check_failed) begin phase<=UPDATE;layer<=0;write_z<=0;end
                    else if(layer==28) begin phase<=SERIALIZE;outer_index<=0;inner_index<=0;end
                    else begin phase<=VERIFY;layer<=layer+1;end
                end
            end
            if(result_valid) begin
                write_z<=write_z+1;
                if(write_z==255) begin
                    if(layer<28) begin layer<=layer+1;phase<=UPDATE;end
                    else begin
                        iterations<=iterations+1;layer<=0;
                        if(iterations==(SEVEN_PASSES?3'd6:3'd5)) begin phase<=SERIALIZE;outer_index<=0;inner_index<=0;end
                        else begin phase<=VERIFY;parity_bad<=0;end
                    end
                end
            end
            if(issue_bit) begin
                bit_bank<=io_column[9:4];hard_valid<=1;hard_last<=outer_index==58111;
                outer_index<=outer_index+1;
                inner_index<=next_inner>=58112?next_inner-58112:next_inner;
                if(outer_index==58111) phase<=LAST;
            end
            if(phase==LAST && hard_valid && hard_ready) phase<=LOAD;
        end
    end
endmodule

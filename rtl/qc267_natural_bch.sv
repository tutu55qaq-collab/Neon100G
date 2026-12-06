// Store two received 256-bit natural columns per beat. Byte bank b, row a
// contains bits x[(a+j mod 227)*256+8*b+j]. This fixed diagonal makes an
// aligned byte of the frozen 257 interleaver a single local RAM read.
module neon_qc267_natural_bch(input wire clk,rst,input wire iv,input wire [511:0] natural_bits,
    output wire ir,output wire ov,input wire ready,output wire [455:0] pieces,
    output wire [6:0] byte_tick,output wire [3:0] slot);
    neon_qc267_natural_store #(.READBACK(0)) store(.clk(clk),.rst(rst),.iv(iv),.natural_bits(natural_bits),
        .ir(ir),.ov(ov),.ready(ready),.pieces(pieces),.byte_tick(byte_tick),.slot(slot),
        .replay(1'b0),.replay_slot(4'd0),.replay_group(6'd0),.replay_half(1'b0),.payload_ready(1'b1));
endmodule

module neon_qc267_natural_store #(parameter READBACK=1)(
    input wire clk,rst,iv,input wire [511:0] natural_bits,output wire ir,ov,input wire ready,
    output wire [455:0] pieces,output wire [6:0] byte_tick,output wire [3:0] slot,
    input wire replay,input wire [3:0] replay_slot,input wire [5:0] replay_group,input wire replay_half,
    output wire replay_ready,input wire payload_ready,output wire payload_valid,output wire [511:0] raw_payload,
    output wire [3:0] payload_slot,output wire [5:0] payload_group,output wire payload_half);
    `include "rtl/qc267_natural_tables.svh"
    localparam STRIPE_BITS=READBACK ? 2 : 1,STRIPES=1<<STRIPE_BITS,AW=11-STRIPE_BITS;
    reg [4:0] written,issued,released;
    reg [6:0] pair_index;
    reg reading;
    reg [7:0] phase;
    wire [7:0] next_phase=reading && phase!=PREFETCH+127 ? phase+1'b1 : 8'd0;
    // The single shared phase drives the registered block ROM one beat ahead
    // of the bank read. Pausing the interface holds both addresses together.
    (* rom_style="block" *) reg [511:0] row_rom[0:255];
    reg [511:0] rows_q;
    initial $readmemh("rtl/qc267_natural_rows.mem",row_rom);
    wire normal_valid,replay_valid;
    wire output_open=!READBACK || !replay_valid || payload_ready;
    wire normal_open=!normal_valid || ready;
    wire advance=normal_open && output_open;
    always @(posedge clk) if(rst || advance) rows_q<=row_rom[rst?8'd0:next_phase];
    assign ov=normal_valid && output_open;
    assign payload_valid=replay_valid && normal_open;
    wire [STRIPE_BITS-1:0] wstripe=written[STRIPE_BITS-1:0],nstripe=issued[STRIPE_BITS-1:0],rstripe=replay_slot[STRIPE_BITS-1:0];
    assign replay_ready=READBACK && !rst && advance && !(reading && nstripe==rstripe);
    wire fetch=replay && replay_ready;
    wire [4:0] freed=READBACK ? released : issued;
    wire write_room=(written-freed)<5'd16 && !(reading && wstripe==nstripe) && !(fetch && wstripe==rstripe);
    assign ir=!rst && write_room && pair_index<114;
    wire ingest=iv && ir;
    wire fill=!rst && write_room && (ingest || pair_index>=114);
    wire write_ram=fill && pair_index>=4;
    wire [6:0] row_pair=pair_index-7'd4;
    wire [AW-1:0] wa={written[3:STRIPE_BITS],row_pair};
    always @(posedge clk) begin
        if(rst) released<=0;
        else if(fetch && replay_group==56 && replay_half) released<=released+1'b1;
    end
    reg [511:0] first_pair[0:3],history[0:3];
    reg [511:0] received;
    always @* case(pair_index)
        113: received={first_pair[0][255:0],natural_bits[255:0]};
        114: received={first_pair[1][255:0],first_pair[0][511:256]};
        115: received={first_pair[2][255:0],first_pair[1][511:256]};
        116: received={first_pair[3][255:0],first_pair[2][511:256]};
        117: received={256'd0,first_pair[3][511:256]};
        default: received=natural_bits;
    endcase
    wire [2559:0] columns={received,history[0],history[1],history[2],history[3]};
    always @(posedge clk) begin
        if(rst) begin written<=0;pair_index<=0;end
        else if(fill) begin
            if(pair_index<4) first_pair[pair_index[1:0]]<=natural_bits;
            history[0]<=received;
            for(integer d=1;d<4;d=d+1) history[d]<=history[d-1];
            if(pair_index==117) begin pair_index<=0;written<=written+1'b1;end
            else pair_index<=pair_index+1'b1;
        end
    end
    always @(posedge clk) begin
        if(rst) begin issued<=0;phase<=0;reading<=0;end
        else if(advance) begin
            if(!reading) reading<=written!=issued;
            else if(phase==PREFETCH+127) begin reading<=0;issued<=issued+1'b1;phase<=0;end
            else phase<=phase+1'b1;
        end
    end
    reg cmd_valid;reg [7:0] cmd_q;reg [3:0] owner_q;
    always @(posedge clk) begin
        if(rst) cmd_valid<=0;
        else if(advance) begin cmd_valid<=reading;cmd_q<=phase;owner_q<=issued[3:0];end
    end
    reg [3:0] replay_owner;reg [5:0] replay_group_q;reg replay_half_q,replay_q;
    always @(posedge clk) begin
        if(rst) replay_q<=0;
        else if(advance) begin
            replay_q<=fetch;replay_owner<=replay_slot;replay_group_q<=replay_group;replay_half_q<=replay_half;
        end
    end
    wire [7:0] raw[0:1][0:31],back_bytes[0:1][0:31];
    for(genvar b=0;b<32;b=b+1) begin : bank
        wire [15:0] tile;
        for(genvar j=0;j<8;j=j+1) begin
            assign tile[j]=columns[256*j+8*b+j];
            assign tile[8+j]=columns[256*(j+1)+8*b+j];
        end
        wire [7:0] row0=rows_q[16*b+:8],row1=rows_q[16*b+8+:8];
        wire [7:0] rb0=natural_back_row(b,0,replay_group,replay_half),rb1=natural_back_row(b,1,replay_group,replay_half);
        reg odd0,odd1,odd_back0,odd_back1;wire [15:0] qa[0:STRIPES-1],qb[0:STRIPES-1];
        always @(posedge clk) if(advance) begin
            odd0<=row0[0];odd1<=row1[0];odd_back0<=rb0[0];odd_back1<=rb1[0];
        end
        for(genvar half=0;half<STRIPES;half=half+1) begin : tickets
            wire we=write_ram && wstripe==half;
            wire replay_read=fetch && rstripe==half;
            wire re=(advance && reading && nstripe==half) || replay_read;
            wire [AW-1:0] aa=we?wa:replay_read?{replay_slot[3:STRIPE_BITS],rb0[7:1]}:{issued[3:STRIPE_BITS],row0[7:1]};
            wire [AW-1:0] ab=replay_read?{replay_slot[3:STRIPE_BITS],rb1[7:1]}:{issued[3:STRIPE_BITS],row1[7:1]};
            (* ram_style="block" *) reg [15:0] mem[0:(1<<AW)-1];reg [15:0] a,c;
            always @(posedge clk) begin
                if(we) mem[aa]<=tile;
                else if(re) a<=mem[aa];
                if(re) c<=mem[ab];
            end
            assign qa[half]=a,qb[half]=c;
        end
        wire [15:0] a=qa[owner_q[STRIPE_BITS-1:0]],c=qb[owner_q[STRIPE_BITS-1:0]];
        assign raw[0][b]=odd0?a[15:8]:a[7:0];
        assign raw[1][b]=odd1?c[15:8]:c[7:0];
        wire [15:0] ar=qa[replay_owner[STRIPE_BITS-1:0]],cr=qb[replay_owner[STRIPE_BITS-1:0]];
        assign back_bytes[0][b]=odd_back0?ar[15:8]:ar[7:0];
        assign back_bytes[1][b]=odd_back1?cr[15:8]:cr[7:0];
    end
    wire [6:0] rd_tick=cmd_q-PREFETCH;
    wire [7:0] rotated[0:3][0:1][0:31];
    reg [6:0] ts[0:2];reg [3:0] owners[0:2];reg [2:0] valid_pipe;
    for(genvar plane=0;plane<2;plane=plane+1) for(genvar b=0;b<32;b=b+1) begin
        assign rotated[0][plane][b]=raw[plane][b];
        for(genvar s=0;s<3;s=s+1) begin
            localparam STEP=1<<(2*s);
            wire [6:0] turn;
            if(s==0) assign turn=rd_tick;else assign turn=ts[s-1];
            reg [7:0] q;
            always @(posedge clk) if(advance) case(turn[2*s+:2])
                0:q<=rotated[s][plane][b];
                1:q<=rotated[s][plane][(b+STEP)%32];
                2:q<=rotated[s][plane][(b+2*STEP)%32];
                3:q<=rotated[s][plane][(b+3*STEP)%32];
            endcase
            assign rotated[s+1][plane][b]=q;
        end
    end
    always @(posedge clk) begin
        if(rst) valid_pipe<=0;
        else if(advance) begin
            valid_pipe<={valid_pipe[1:0],cmd_valid && cmd_q>=PREFETCH};
            ts[0]<=rd_tick;owners[0]<=owner_q;
            for(integer d=1;d<3;d=d+1) begin ts[d]<=ts[d-1];owners[d]<=owners[d-1];end
        end
    end
    assign normal_valid=valid_pipe[2],byte_tick=ts[2],slot=owners[2];
    if(READBACK) begin : replay_order
        wire [7:0] origin=8'd20-{2'd0,replay_group_q};
        reg [4:0] turn[0:2];reg [10:0] id[0:2];reg [2:0] v;
        always @(posedge clk) begin
            if(rst) v<=0;
            else if(advance) begin
                v<={v[1:0],replay_q};turn[0]<=origin[7:3];id[0]<={replay_owner,replay_group_q,replay_half_q};
                for(integer d=1;d<3;d=d+1) begin turn[d]<=turn[d-1];id[d]<=id[d-1];end
            end
        end
        wire [7:0] shifted[0:3][0:1][0:31];
        for(genvar plane=0;plane<2;plane=plane+1) for(genvar b=0;b<32;b=b+1) begin
            assign shifted[0][plane][b]=back_bytes[plane][b];
            for(genvar s=0;s<3;s=s+1) begin
                localparam STEP=1<<(2*s);
                wire [5:0] shift;
                if(s==0) assign shift={1'b0,origin[7:3]};else assign shift={1'b0,turn[s-1]};
                reg [7:0] q;
                always @(posedge clk) if(advance) case(shift[2*s+:2])
                    0:q<=shifted[s][plane][b];
                    1:q<=shifted[s][plane][(b+STEP)%32];
                    2:q<=shifted[s][plane][(b+2*STEP)%32];
                    3:q<=shifted[s][plane][(b+3*STEP)%32];
                endcase
                assign shifted[s+1][plane][b]=q;
            end
            assign raw_payload[256*plane+8*b+:8]=shifted[3][plane][b];
        end
        assign replay_valid=v[2];
        assign {payload_slot,payload_group,payload_half}=id[2];
    end else begin
        assign replay_valid=0,raw_payload=0,payload_slot=0,payload_group=0,payload_half=0;
    end
    for(genvar g=0;g<57;g=g+1) begin : constituent
        localparam WRAP=exception_tick(g),BANK=exception_bank(g),PORT=exception_port(g),WHEN=exception_cycle(g);
        localparam [7:0] PATCH=exception_mask(g);
        wire [7:0] regular=rotated[3][g/32][g%32];
        wire [7:0] data;
        if(PATCH!=0) begin
            // The latest patched byte is 126. It has left the last rotation
            // stage by the edge that saves the next word's first exception.
            // All three stages and this latch share the same advance signal.
            reg [7:0] saved;
            always @(posedge clk) if(advance && cmd_valid && cmd_q==WHEN)
                saved<=raw[PORT][BANK];
            assign data=byte_tick==WRAP ? (regular & ~PATCH) | (saved & PATCH) : regular;
        end else assign data=regular;
        assign pieces[8*g+:8]=data & natural_keep(g,byte_tick);
    end
endmodule

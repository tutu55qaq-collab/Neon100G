"""Wire first-consumer addresses for the received-column memory."""
from heapq import heappop,heappush


def tile_connections(first, starts, rotations, mult, helper, lead, nibble, hdata):
    lines=['    reg [15:0] lift_rotations;',
           '    always @* case(pair_index)']
    for pair in range(128):
        amounts=[]
        for c in (2*pair,2*pair+1):
            r,_,shift=first[c]
            amounts.append((rotations[r]+mult*shift)%256)
        lines.append(f"        7'd{pair}: lift_rotations=16'h{amounts[1]:02x}{amounts[0]:02x};")
    lines+=['        default: lift_rotations=0;endcase',
            '    wire wen;wire [3:0] wtag;wire [1:0] wtile;wire [4:0] block_no;',
            '    wire [3327:0] columns;reg [1:0] previous_owner;',
            '    always @(posedge clk) previous_owner<=phase[1:0];',
            f'    neon_qc267_tile_ingress #(.MULT({mult})) front(clk,rst,put,pair_index,input_slot,pair_data,'
            'lift_rotations,wen,wtag,wtile,block_no,columns);']
    controls={}
    for bank in range(64):
        tags,blocks=[],[]
        lines.append(f'    wire [51:0] bq{bank};')
        for owner in range(4):
            c=bank+64*owner
            r,e,_=first[c]
            # There is a synchronous RAM read and a bank-to-column register.
            # Read 2..5 clocks early so each RAM serves exactly one column per tick.
            pre=2+(lead+starts[r]-2-owner)%4
            key=(r,pre)
            if key not in controls:
                ident=f'r{r}d{pre}'
                controls[key]=ident
                lines += [f'    wire [62:0] token{ident};wire [6:0] future{ident};wire [3:0] tag{ident};',
                          f'    neon_qc267_layer_control #(.OFFSET({lead+starts[r]-pre+1})) ahead{ident}'
                          f'(phase,visit_index,history,,token{ident},,future{ident});',
                          f'    assign tag{ident}=token{ident}[3] ? token{ident}[6+:4] : token{ident}[4] ? '
                          f'token{ident}[22+:4] : token{ident}[38+:4];']
            ident=controls[key]
            tags.append(f'tag{ident}')
            blocks.append(f'future{ident}[6:2]')
            lines += [f'    wire [11:0] normal{c};wire [3:0] fourth{c};',
                      f"    neon_qc267_tile_column #(.DELAY({pre-2})) col{c}(clk,previous_owner==2'd{owner},"
                      f'bq{bank},ph[{r}][1:0],normal{c},fourth{c});']
            for role in range(3): nibble[3*r+role,e]=f'normal{c}[{4*role}+:4]'
            hdata[helper[r],e][r]=f'fourth{c}'
        def select(values):
            return ''.join(f"phase[1:0]==2'd{k} ? {v} : " for k,v in enumerate(values[:3]))+values[3]
        lines.append(f'    neon_qc267_tile_bank #(.ULTRA({int(bank<40)})) bank{bank}(clk,wen,wtag,wtile,block_no,'
                     f'columns[{52*bank}+:52],{select(tags)},phase[1:0],{select(blocks)},bq{bank});')
    return lines


def orientation(start,owner,u,base_angle,banks):
    pre=2+(start-2-owner)%6
    low=(u+(start-pre-owner)//6)%banks
    choices=[]
    for off in range(low,14,banks):
        begin=18*((-off)%14)
        choices.append(((base_angle+begin+begin//63)%256,begin,off))
    angle,begin,off=min(choices)
    return pre,angle,begin,off


def scheduled_slots(first,starts,rotations,mult,lead,banks=14):
    # Minimum-cost rectangular matching. A stripe has 64 columns and 84
    # possible (clock, bank) positions. An edge is legal when its fixed
    # write orientation fits within nineteen adjacent lift positions.
    assigned={}
    stripes=56//banks
    for stripe in range(stripes):
        cols=list(range(stripe,256,stripes))
        ncols=len(cols);nsites=6*banks
        costs=[]
        for c in cols:
            r,_,shift=first[c];start=lead+starts[r]
            row=[]
            for n in range(nsites):
                owner,u=divmod(n,banks)
                pre,angle,_,_=orientation(start,owner,u,rotations[r]+mult*shift,banks)
                row.append((pre-2)*4+(pre>2) if angle<19 else 100000)
            costs.append(row)
        # Potentials for the shortest augmenting paths of this assignment.
        a=[0]*(ncols+1);b=[0]*(nsites+1);owner_of=[0]*(nsites+1);via=[0]*(nsites+1)
        for row in range(1,ncols+1):
            owner_of[0]=row;at=0;distance=[10**10]*(nsites+1);used=set()
            while True:
                used.add(at);i=owner_of[at]
                for j in range(1,nsites+1):
                    if j in used: continue
                    step=costs[i-1][j-1]-a[i]-b[j]
                    if step<distance[j]: distance[j]=step;via[j]=at
                j=min((k for k in range(1,nsites+1) if k not in used),key=distance.__getitem__)
                delta=distance[j]
                for k in used: a[owner_of[k]]+=delta;b[k]-=delta
                for k in range(1,nsites+1):
                    if k not in used: distance[k]-=delta
                at=j
                if owner_of[at]==0: break
            while at:
                prev=via[at];owner_of[at]=owner_of[prev];at=prev
        for index,row in enumerate(owner_of[1:]):
            if row:
                if costs[row-1][index]>=100000: raise ValueError('Unmatched physical column')
                assigned[cols[row-1]]=divmod(index,banks)
    return assigned


def helper_slots(columns,starts,lead,stripe):
    ends={c:lead+starts[r]+20 for c,(r,*_) in columns.items() if c%4==stripe}
    for span in range(2,85):
        by_tick={}
        def reserve(c,seen):
            for delay in range(2,span+1):
                tick=(ends[c]-delay)%84
                if tick in seen: continue
                seen.add(tick)
                if tick not in by_tick or reserve(by_tick[tick],seen):
                    by_tick[tick]=c
                    return True
            return False
        if all(reserve(c,set()) for c in ends):
            return {c:(ends[c]-tick)%84 for tick,c in by_tick.items()}
    raise ValueError('Unscheduled helper column')


def striped_slots(first,starts,rotations,mult,lead):
    # Each input side can write either of two sets of 14 physical banks.
    # Their lift origins differ by a fixed 64 positions, a wire rotation
    # of 63 ordinary nibbles. Exactly 64 columns must fit in each set.
    assigned={};stripes={};rows={}
    for side in (0,1):
        sink=299
        graph=[[] for _ in range(sink+1)]
        def edge(a,b,capacity,cost):
            ident=len(graph[a])
            graph[a].append([b,capacity,cost,len(graph[b])])
            graph[b].append([a,0,-cost,ident])
            return ident
        arcs={}
        for half in (0,1):
            edge(297+half,sink,64,0)
            for site in range(84): edge(129+84*half+site,297+half,1,0)
        for i in range(128):
            c=2*i+side;r,_,shift=first[c];arcs[c]=[]
            edge(0,1+i,1,0)
            for half in (0,1):
                for owner in range(6):
                    for u in range(14):
                        pre,angle,_,_=orientation(lead+starts[r],owner,u,rotations[r]+mult*shift,14)
                        if (angle-64*half)%256>=16: continue
                        site=(6*u-owner)%84
                        cost=32*(site%4==(half+side)%4)+2*(pre-2)+(pre>2)
                        ident=edge(1+i,129+84*half+site,1,cost)
                        arcs[c].append((ident,half,owner,u))
        cost_to=[0]*len(graph)
        for _ in range(128):
            distance=[10**8]*len(graph);previous=[None]*len(graph)
            distance[0]=0;pending=[(0,0)]
            while pending:
                score,node=heappop(pending)
                if score!=distance[node]: continue
                for k,(other,free,cost,_) in enumerate(graph[node]):
                    proposed=score+cost+cost_to[node]-cost_to[other]
                    if free and proposed<distance[other]:
                        distance[other]=proposed;previous[other]=(node,k);heappush(pending,(proposed,other))
            if previous[sink] is None: raise ValueError('Cannot allocate 128 columns to two quarter-shifted stripes')
            for n,dist in enumerate(distance):
                if dist<10**8: cost_to[n]+=dist
            n=sink
            while n:
                parent,k=previous[n];forward=graph[parent][k]
                forward[1]-=1;graph[n][forward[3]][1]+=1;n=parent
        occupied=[0,0]
        for c,choices in arcs.items():
            chosen=[(h,o,u) for k,h,o,u in choices if graph[1+c//2][k][1]==0]
            if len(chosen)!=1: raise ValueError('Ambiguous column write bank')
            half,owner,u=chosen[0]
            stripes[c]=2*half+side;rows[c]=occupied[half];occupied[half]+=1;assigned[c]=owner,u
        if occupied!=[64,64]: raise ValueError('Unbalanced physical memory')
    return assigned,stripes,rows


def phase_lookup(name, wire, entries, indexed):
    if indexed:
        # Unassigned service slots never reach a valid check input.
        rows=','.join("9'bxxxxxxxxx" if value is None else f"9'h{value:03x}" for value in reversed(entries))
        return [f'    wire [8:0] {wire};',
                f'    neon_qc267_visit_rom #(.CONTENT({{{rows}}})) {name}(phase,{wire});']
    table=sum(value<<(9*k) for k,value in enumerate(entries))
    return [f"    localparam [755:0] {name}=756'h{table:0189x};",
            f'    wire [8:0] {wire}={name}[9*phase+:9];']


def phase_connections(first, starts, rotations, mult, helper, lead, nibble, hdata, direct=False, streamed=False, folded=False, mapped=False, diagonal=False, striped=False, indexed=False, fine=False, slots=16):
    columns={};offsets={};banks=7 if folded else 14;stripes=56//banks
    memory_width=',.ADDR_BITS(9)' if slots==8 else ''
    stripes_of={c:c%stripes for c in first};row_of={c:c//4 for c in first}
    if striped: sites_by_column,stripes_of,row_of=striped_slots(first,starts,rotations,mult,lead)
    else: sites_by_column=scheduled_slots(first,starts,rotations,mult,lead,banks) if direct else {}
    for c,(r,e,shift) in first.items():
        owner,u=sites_by_column[c] if direct else divmod(c//4,11)
        pre,rotation,begin,offsets[c]=orientation(lead+starts[r],owner,u,rotations[r]+mult*shift,banks)
        quarter_bias=stripes_of[c]//2 if striped else 0
        descriptor=(rotation-64*quarter_bias)%256|((begin%63)//9<<8)|((begin//63-quarter_bias)%4<<11)
        columns[c]=(r,e,owner,u,pre,descriptor)
    lines=['    reg [25:0] orientation;',
           '    always @* case(pair_index)']
    for pair in range(128):
        desc=columns[2*pair][-1]|(columns[2*pair+1][-1]<<13)
        lines.append(f"        7'd{pair}: orientation=26'h{desc:07x};")
    lines+=['        default: orientation=0;endcase',
            '    wire [1007:0] chunks[0:1];wire [15:0] helpers[0:1];',
            '    reg wr;reg [6:0] pair_q;reg [3:0] slot_q;',
            '    wire [2:0] owner=phase%6;wire [3:0] sector=phase/6;',
            '    reg [2:0] last_owner;reg [3:0] last_sector;',
            '    always @(posedge clk) begin wr<=!rst && put;pair_q<=pair_index;slot_q<=input_slot;',
            '        last_owner<=owner;last_sector<=sector;end']
    for side in range(2):
        pack='neon_qc267_fine_pack' if fine else 'neon_qc267_phase_pack'
        if fine and any((v[-1]&255)>=16 for c,v in columns.items() if c%2==side):
            raise ValueError('Fine rotation exceeds the allocated four-bit range')
        lines.append(f'    {pack} #(.MULT({mult})) pack{side}(clk,pair_data[{1024*side}+:1024],'
                     f'orientation[{13*side}+:8],orientation[{13*side+8}+:3],orientation[{13*side+11}+:2],'
                     f'chunks[{side}],helpers[{side}]);')
    if striped:
        lines+=['    reg [13:0] write_map,write_map_q;always @* case(pair_index)']
        for i in range(128):
            codes=[64*(stripes_of[2*i+s]//2)+row_of[2*i+s] for s in (0,1)]
            lines.append(f"        7'd{i}: write_map=14'h{codes[0]+128*codes[1]:04x};")
        lines+=['        default: write_map=0;endcase','    always @(posedge clk) write_map_q<=write_map;']
    if folded:
        lines+=['    reg late_wr;reg [6:0] late_pair;reg [3:0] late_slot;reg [503:0] upper[0:1];',
                '    always @(posedge clk) begin late_wr<=!rst && wr;late_pair<=pair_q;late_slot<=slot_q;',
                '        upper[0]<=chunks[0][1007:504];upper[1]<=chunks[1][1007:504];end',
                '    wire [3:0] return_step=last_sector>=7 ? last_sector-7 : last_sector;']
    if direct:
        lines+=['    wire [3:0] grant_slot[0:15],age_slot[0:7];',
                '    for(genvar v=0;v<16;v=v+1) begin',
                '        wire [62:0] tok=history[63*v+:63];',
                '        assign grant_slot[v]=tok[3] ? tok[6+:4] : tok[4] ? tok[22+:4] : tok[38+:4];',
                '    end',
                '    for(genvar age=0;age<8;age=age+1) begin',
                '        wire [3:0] from=visit_index-age;assign age_slot[age]=grant_slot[from];',
                '    end']
    controls={}
    helper_reads=[helper_slots(columns,starts,lead,s) for s in range(4)] if streamed else []
    helper_delays={c:delay for stripe_reads in helper_reads for c,delay in stripe_reads.items()}
    if striped:
        for stripe,delays in enumerate(helper_reads):
            lines.append(f'    wire [{16*max(delays.values())-1}:0] tap{stripe};')
    for stripe in range(stripes):
        sites={(item[2],item[3]):c for c,item in columns.items() if stripes_of[c]==stripe}
        lines+= [f'    wire [{10*banks-1}:0] physical_addr{stripe};',
                 f'    wire [{72*banks-1}:0] raw{stripe},returned{stripe};']
        if diagonal:
            lines.append(f'    neon_qc267_diagonal_return data{stripe}(clk,phase,raw{stripe},returned{stripe});')
        elif mapped:
            lines.append(f'    neon_qc267_return_rotate data{stripe}(raw{stripe},last_sector,returned{stripe});')
        else:
            lines.append(f'    neon_qc267_phase_rotate #(.WIDTH(72),.INVERSE(1),.BANKS({banks})) data{stripe}(raw{stripe},'
                         f'{"return_step" if folded else "last_sector"},returned{stripe});')
        if not direct:
            lines+= [f'    wire [139:0] address{stripe};',
                     f'    neon_qc267_phase_rotate #(.WIDTH(10)) addr{stripe}(address{stripe},sector,physical_addr{stripe});']
        if streamed and stripe<4:
            delays=helper_reads[stripe]
            desc=[None if indexed else 0]*84
            for c,delay in delays.items():
                absolute=lead+starts[columns[c][0]]+20-delay
                desc[absolute%84]=(absolute//84)<<6|c//4
            length=max(delays.values())-1
            lines += [*phase_lookup(f'HS{stripe}',f'hr{stripe}',desc,indexed),
                      *([] if striped else [f'    wire [{16*(length+1)-1}:0] tap{stripe};']),
                      f"    neon_qc267_helper_store #(.LAST({length}){memory_width}) hs{stripe}(clk,wr && pair_q[0]==1'b{stripe//2},"
                      f'{{slot_q,pair_q[6:1]}},{{age_slot[hr{stripe}[8:6]],hr{stripe}[5:0]}},helpers[{stripe%2}],tap{stripe});']
        if folded:
            choose=f"(wr && pair_q[0]==1'b{(stripe//2)%2})"
            wen=f"(wr && pair_q[1:0]==2'd{stripe//2} || late_wr && late_pair[1:0]==2'd{stripe//2})"
            wa=f"{choose} ? {{slot_q,pair_q[6:2],1'b0}} : {{late_slot,late_pair[6:2],1'b1}}"
            lines+= [f'    wire [503:0] write_data{stripe}={choose} ? chunks[{stripe%2}][503:0] : upper[{stripe%2}];']
        elif striped:
            side=stripe%2
            wen=f"(wr && write_map_q[{7*side+6}]==1'b{stripe//2})"
            wa=f'{{slot_q,write_map_q[{7*side}+:6]}}'
            lines+= [f'    wire [2015:0] circular{stripe}={{chunks[{side}],chunks[{side}]}};',
                     f'    wire [1007:0] write_data{stripe}=circular{stripe}[{252*(stripe//2)}+:1008];']
        else:
            wen=f"(wr && pair_q[0]==1'b{stripe//2})";wa='{slot_q,pair_q[6:1]}'
        for b in range(banks):
            if direct:
                words=[]
                for tick in range(84):
                    pos=tick%6,(b-tick//6)%banks
                    if pos not in sites: words.append(None if indexed else 0);continue
                    c=sites[pos];r,_,_,_,pre,_=columns[c];offset=lead+starts[r]-pre
                    age=offset//84+int(tick<offset%84)
                    if not 0<=age<8: raise ValueError('Grant history too short')
                    logical=((tick-offset)%84)//6
                    physical=(logical+offsets[c])%14
                    if physical%banks!=b: raise ValueError('Wrong scheduled read bank')
                    row=(c//8)*2+physical//7 if folded else row_of[c]
                    words.append(age<<6|row)
                lines+= [*phase_lookup(f'ROM{stripe}_{b}',f'loc{stripe}_{b}',words,indexed),
                         f'    assign physical_addr{stripe}[{10*b}+:10]={{age_slot[loc{stripe}_{b}[8:6]],loc{stripe}_{b}[5:0]}};']
            data=f'write_data{stripe}' if folded or striped else f'chunks[{stripe%2}]'
            lines.append(f'    neon_qc267_phase_bank #(.ULTRA({int(banks*stripe+b<40)}){memory_width}) mem{stripe}_{b}'
                         f'(clk,{wen},{wa},physical_addr{stripe}[{10*b}+:10],{data}[{72*b}+:72],raw{stripe}[{72*b}+:72]);')
            if b>=11 and not direct:
                lines.append(f"    assign address{stripe}[{10*b}+:10]=10'b0;")
                continue
            choices=[]
            for owner in range(6):
                c=sites.get((owner,b))
                if c is None: continue
                r,e,_,_,pre,_=columns[c]
                key=r,pre
                if not direct and key not in controls:
                    ident=f'p{r}d{pre}'
                    controls[key]=ident
                    # At this read clock the future first-use tag is already in history.
                    lines.extend([f'    wire [62:0] tok{ident};wire [3:0] future{ident};',
                        f'    neon_qc267_layer_control #(.OFFSET({lead+starts[r]-pre+1})) when{ident}'
                        f'(phase,visit_index,history,,tok{ident},,);',
                        f'    assign future{ident}=tok{ident}[3] ? tok{ident}[6+:4] : tok{ident}[4] ? '
                        f'tok{ident}[22+:4] : tok{ident}[38+:4];'])
                if not direct:
                    ident=controls[key]
                    choices.append(f"{{future{ident},6'd{c//4}}}")
                extra=f'fourth{c}'
                if diagonal:
                    site=(6*b-owner)%84
                    origin=f'returned{stripe}[{12*site}+:12]'
                    lines.append(f'    wire [11:0] normal{c};')
                    if pre==2: lines.append(f'    assign normal{c}={origin};')
                    else: lines.append(f'    neon_qc267_tile_delay #(.WIDTH(12),.D({pre-2})) col{c}(clk,{origin},normal{c});')
                else: lines+= [f'    wire [11:0] normal{c};wire [3:0] fourth{c};',
                         f"    wire [2:0] select{c}=(ph[{r}]+7'd{pre-2})%6;",
                         f"    neon_qc267_phase_column #(.DELAY({pre-2}),.LOCAL_HELPER({int(not streamed)})) col{c}(clk,last_owner==3'd{owner},"
                         f"returned{stripe}[{72*b}+:72],select{c},wr && pair_q==7'd{c//2},slot_q,tag[{r}],"
                         f'helpers[{stripe%2}],next_ph[{r}],normal{c},fourth{c});']
                if streamed:
                    base=16*(helper_delays[c]-1)
                    extra=f'special{c}'
                    lines+= [f'    wire [15:0] qtr{c}=tap{c%4}[{base}+:16];',
                             f'    wire [1:0] hx{c}=ph[{r}]<21 ? 0 : ph[{r}]<42 ? 1 : ph[{r}]<63 ? 2 : 3;',
                             f'    wire [3:0] {extra}=qtr{c}[4*hx{c}+:4];']
                for role in range(3): nibble[3*r+role,e]=f'normal{c}[{4*role}+:4]'
                hdata[helper[r],e][r]=extra
            if not direct:
                selector=''.join(f"owner==3'd{k} ? {v} : " for k,v in enumerate(choices[:-1]))
                lines.append(f'    assign address{stripe}[{10*b}+:10]={selector}{choices[-1]};')
    return lines

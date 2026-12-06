"""Transpose the final information signs directly into the 57 outgoing BCH groups."""
from collections import Counter,defaultdict,deque

from wp2_qc267_geometry import LEAD,concatenate
from wp2_qc267_stream_checks import producers


FILE='rtl/qc267_bch_banks.sv'
READ_DELAY=8
ROTATE_STAGES=4
SCAN_DELAY=READ_DELAY+ROTATE_STAGES


def bit_routes(schedule):
    last=producers(schedule)
    columns=[[[] for _ in range(8)] for _ in range(227)]
    assigned=set()
    for g in range(57):
        for offset in range(1023):
            k=1023*g+offset
            if k>=58112: continue
            c,z=divmod((257*k)%58112,256)
            b,i=divmod(offset,256)
            # A borrow at i<g shifts the source to the preceding column.
            # The wrap at i=0 shares the spare readout used by i>=227.
            spare=int(i>=227 or (i==0 and g>0))
            site=(119*g+30*b+i-(i<g))%227
            if c!=site or (c,b,spare,g) in assigned: raise ValueError('Conflicting BCH bank permutation')
            assigned.add((c,b,spare,g))
            r,_,shift,_=last[c]
            ix=(schedule['lift_multiplier']*(z-shift)-schedule['rotations'][r])%256
            quarter,within=divmod(ix,64)
            time=21*quarter+min(within//3,20);role=3 if within==63 else within%3
            columns[c][2*b+spare].append((time,role,g))
    if len(assigned)!=58112 or any(sum(map(len,c))!=256 for c in columns):
        raise ValueError('Incomplete final hard decisions')
    return columns,last


def schedule_writes(events,aligned,read):
    arrivals=defaultdict(list)
    for epoch in range(3):
        for start,role,group in sorted(events):
            arrivals[84*epoch+start].append((epoch,start,role,group))
    pending=deque();table=[None]*84;written=set()
    for now in range(3*84):
        pending.extend(arrivals[now])
        if not pending: continue
        epoch,start,role,group=pending.popleft()
        if epoch!=1: continue
        w=now-84;p=(aligned+w)%84
        if table[p] is not None or group in written: raise ValueError('Two writes on one local port')
        # Same-epoch data must have been written before the synchronous
        # read, and the following same-parity epoch must still be in flight.
        if not aligned+w < read+group < aligned+w+168: raise ValueError('Overwritten or late BCH constituent')
        table[p]=(w-start,role,group,((aligned+w)//84)&1);written.add(group)
    if len(written)!=len(events): raise ValueError('Unscheduled BCH bank writes')
    return table


def table(lines,name,values,key,width,index):
    # Give only the valid service positions a defined value. No RAM write
    # or consumer reads any of the unspecified combinations.
    choices=['x'*width if v is None else f'{key(v):0{width}b}' for v in values]
    if len(set(choices)-{'x'*width})==1:
        value=next(s for s in choices if s!='x'*width)
        lines.append(f"    wire [{width-1}:0] {name}={width}'b{value};")
        return
    lines.append(f'    wire [{width-1}:0] {name};')
    for bit in range(width):
        plane=''.join(v[width-1-bit] for v in reversed(choices))
        lines.append(f"    localparam [{len(choices)-1}:0] {name}_bit{bit}={len(choices)}'b{plane};"
                     f'assign {name}[{bit}]={name}_bit{bit}[{index}];')


def column(lines,c,ports,source,aligned,read,schedule):
    r,e,_,helper=source
    physical=[29*u+e for u in (3*r,3*r+1,3*r+2,helper)]
    pins=concatenate([f'signs[{3*p}+:3]' for p in physical])
    tables=[schedule_writes(events,aligned,read) for events in ports]
    max_lag=max(v[0] for entries in tables for v in entries if v is not None)
    delay=max(schedule['starts'])-schedule['starts'][r]
    lines.append(f'    if(1) begin : column_{c}')
    if delay:
        lines.append(f'    wire [11:0] aligned;neon_qc267_tile_delay #(.WIDTH(12),.D({delay})) retain(clk,{pins},aligned);')
    else: lines.append(f'    wire [11:0] aligned={pins};')
    lines.append(f'    wire [11:0] age[0:{max_lag}];assign age[0]=aligned;')
    for n in range(1,max_lag+1):
        lines.append(f'    reg [11:0] d{n};always @(posedge clk) d{n}<=age[{n-1}];assign age[{n}]=d{n};')
    for bank,entries in enumerate(tables):
        lines.append(f'    if(1) begin : bank_{bank}')
        groups=sorted(item[2] for item in entries if item is not None)
        indices={g:n for n,g in enumerate(groups)} if bank%2 else {g:g for g in groups}
        width=max(1,max(indices.values()).bit_length())
        table(lines,'wa',entries,lambda x:indices[x[2]],width,'phase')
        if bank%2:
            table(lines,'ra',[indices.get(g) for g in range(57)],int,width,'read_group')
        else: lines.append(f'    wire [{width-1}:0] ra=read_group;')
        options=list(dict.fromkeys(v[:2] for v in entries if v is not None))
        # Balance a phase-decoded selection tree, folding all three
        # independent codeword slots through the same control signal.
        def select(values):
            if len(values)==1:
                lag,role=values[0];return f'age[{lag}][{3*role}+:3]'
            middle=len(values)//2
            selected=set(values[:middle])
            mask=sum(1<<p for p,x in enumerate(entries) if x is not None and x[:2] in selected)
            label=f'pick_{mask:x}'
            lines.append(f"    localparam [83:0] {label}=84'h{mask:021x};")
            return f'({label}[phase] ? {select(values[:middle])} : {select(values[middle:])})'
        value=select(options)
        we=sum(1<<p for p,v in enumerate(entries) if v is not None)
        odd=sum(1<<p for p,v in enumerate(entries) if v is not None and v[3])
        lines.extend([f"    localparam [83:0] ENABLE=84'h{we:021x},EPOCH=84'h{odd:021x};",
            '    wire write_epoch=visit_index[0]^EPOCH[phase];',
            f'    (* ram_style="distributed" *) reg [2:0] store[0:{(2<<width)-1}];reg [2:0] q;',
            f'    always @(posedge clk) begin if(ENABLE[phase]) store[{{write_epoch,wa}}]<={value};',
            '        q<=store[{read_epoch,ra}];end',
            f'    assign stage[0][{c}][{3*bank}+:3]=q;',
            '    end'])
    lines.append('    end')
    return max_lag


def generate(work,schedule):
    columns,last=bit_routes(schedule)
    aligned=LEAD+max(schedule['starts'])+8
    read=aligned+85+READ_DELAY
    lines=['module neon_qc267_bch_banks(input wire clk,input wire [6:0] phase,input wire [3:0] visit_index,',
           '    input wire [7742:0] signs,input wire [5:0] scan_group,output wire [3068:0] hard);',
           '    wire [23:0] stage[0:4][0:226];',
           f'    wire [6:0] local_read=phase>={read%84} ? phase-{read%84} : phase+{84-read%84};',
           '    wire [5:0] read_group=local_read<57 ? local_read : 0;',
           f"    wire read_epoch=visit_index[0]^1'b{read//84%2}^(phase<{read%84});"]
    longest=max(column(lines,c,ports,last[c],aligned,read,schedule) for c,ports in enumerate(columns))
    table(lines,'offset',list(range(57)),lambda g:119*g%227,8,'read_group')
    lines+=['    reg [7:0] rot[0:3];always @(posedge clk) begin rot[0]<=offset;',
            '        for(integer n=1;n<4;n=n+1) rot[n]<=rot[n-1];end']
    for s in range(ROTATE_STAGES):
        step=4**s
        lines.extend([f'    for(genvar c=0;c<227;c=c+1) begin : rotation{s}',
            f'        reg [23:0] moved;always @(posedge clk) case(rot[{s}][{2*s}+:2])',
            *[f"            2'd{k}: moved<=stage[{s}][(c+{step*k})%227];" for k in range(4)],
            f'        endcase assign stage[{s+1}][c]=moved;end'])
    for i in range(1023):
        b,k=divmod(i,256)
        regular=f'stage[4][{(30*b+k)%227}][{6*b}+:3]'
        if k>=227:
            bits=f'stage[4][{(30*b+k-227)%227}][{6*b+3}+:3]'
        elif k<56:
            borrow=f'stage[4][{(30*b+k-1)%227}][{6*b+(3 if k==0 else 0)}+:3]'
            bits=f'(scan_group>{k} ? {borrow} : {regular})'
        else: bits=regular
        if i>=824: bits=f"(scan_group==56 ? 3'd0 : {bits})"
        lines.append(f'    wire [2:0] hard_{i}={bits};')
        for j in range(3): lines.append(f'    assign hard[{1023*j+i}]=hard_{i}[{j}];')
    (work/FILE).write_text('\n'.join(lines)+'\nendmodule\n')
    return dict(initial_read=read,scan_delay=SCAN_DELAY,maximum_local_write_delay=longest,
                data_columns=len(columns),checked_bit_positions=58112)

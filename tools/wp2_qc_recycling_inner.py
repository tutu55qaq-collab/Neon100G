"""Build a hardware feedback loop from every physical posterior bank through all 267 checks."""
from argparse import ArgumentParser
from array import array
from collections import Counter, defaultdict
import json
import re
import shutil
import struct
import subprocess

from common import DEFAULT_BIN,ROOT,digest,stage,run_tool
from wp2_compare import build
from wp2_hardware import publish
from wp2_qc_recycling_awgn import physical_layout,received_fixture,write_geometry
from wp2_qc_recycling_control import address_instance,literal
from wp2_qc_recycling_fabric import PERIOD,cyclic_graph,graph_paths,exceptional_layout
from wp2_qc_recycling_front import chosen
from wp2_qc_parallel import RTL as BACKEND_RTL


RTL=['rtl/qc_recycling_ram.sv','rtl/qc_recycling_address.sv','rtl/qc_recycling_checks.sv',
     'rtl/qc_min_sum_lane.sv','rtl/qc_state38.sv']
TOP='rtl/qc_recycling_inner.sv'


def map_tapped_updates(work):
    target=work/'rtl/qc_min_sum_lane.sv'
    alternate=(work/'rtl/qc267_tapped_add.sv').read_text()
    body=re.search(r'^module neon_qc267_tapped_add\b[\s\S]*?\bendmodule\b',alternate,re.M)
    if not body: raise ValueError('Missing validated six/seven-bit carry implementation')
    selected=body[0].replace('module neon_qc267_tapped_add','module neon_qc_selected_add',1)
    source,count=re.subn(r'^module neon_qc_selected_add\b[\s\S]*?\bendmodule\b',lambda _:selected,target.read_text(),flags=re.M)
    if count!=1: raise ValueError('Expected one signed-update implementation')
    target.write_text(source)


def mux(options,phase):
    counts=Counter(x for x in options if x is not None)
    if not counts: return "18'd0"
    most=counts.most_common(1)[0][0]
    choices=[most if value is None else value for value in options]
    def select(items):
        if len(items)==1: return items[0]
        mid=len(items)//2
        left=set(items[:mid]);mask=literal([v in left for v in choices],1)
        return f'(at_phase({mask},{phase})?{select(items[:mid])}:{select(items[mid:])})'
    return select(list(counts))


def generate(work,layout,independent=False,local_memory=False,joint_orbits=False,carry_rank=False,carry_writes=False):
    short_banks=set(chosen(layout)) if local_memory else set()
    fields,spill=graph_paths(**layout.get('schedule',{}))
    extra,_=exceptional_layout(spill,layout.get('schedule',{}),layout.get('pinned_helper_reads',False))
    profiles=[f['lag'] for f in fields]+extra
    with (work/'geometry.bin').open('rb') as f:
        _,count=struct.unpack('<ii',f.read(8))
        f.seek(4*count*(1+3*PERIOD),1)
        clocks=array('i');clocks.fromfile(f,7424*2)
        pins=array('i');pins.fromfile(f,7424*29*7)
    produced=defaultdict(lambda:[None]*PERIOD)
    consumed=defaultdict(lambda:[None]*PERIOD)
    wrap=defaultdict(lambda:[False]*PERIOD)
    degrees=[[0]*PERIOD for _ in range(89)]
    rows,_=cyclic_graph(layout.get('schedule',{}).get('layer_order'))
    column_degree=Counter(col for row in rows for col,_ in row)
    delays=set()
    def value(kind,source,depth):
        if depth: delays.add((kind,source,depth));return f'{kind}_{source}_{depth}'
        return f'updated[{18*source}+:18]' if kind=='wr' else f'previous[{source}]'
    for c in range(7424):
        t,unit=clocks[2*c:2*c+2];phase=t%PERIOD
        degree=len(rows[c//256])
        if degrees[unit][phase]: raise ValueError('Two checks on one physical unit')
        degrees[unit][phase]=degree
        for e in range(degree):
            k=7*(29*c+e)
            _,read_port,early,write_port,late,first,_=pins[k:k+7]
            pin=29*unit+e
            wp=(t+8+late)%PERIOD
            if produced[write_port][wp] is not None: raise ValueError('Duplicate physical write')
            produced[write_port][wp]=value('wr',pin,late)
            consumed[pin][phase]=value('rd',read_port,early)
            wrap[pin][phase]=bool(first)
    lines=["""// Generated from the complete cyclic QC graph and physically allocated port pairs.
module neon_qc_recycling_inner(input wire clk,rst,input wire [88:0] issue,first,
    input wire [46457:0] channel,output wire ready,output wire [88:0] retire,output wire [46457:0] updated);
    function automatic at_phase(input [83:0] mask,input [6:0] ph); at_phase=mask[ph];endfunction
    reg [6:0] phase,ph0,ph1,write_phase,read_phase;reg [2:0] warm;
    reg [10:0] cursor,future_cursor;reg [88:0] valid_q,first_q;reg [46457:0] channel_q;
    wire advance=1'b1;wire run=ready && !rst;assign ready=warm[2];
    always @(posedge clk) begin
        if(rst) begin phase<=0;ph0<=0;ph1<=0;write_phase<=0;read_phase<=0;warm<=0;cursor<=0;future_cursor<=0;valid_q<=0;first_q<=0;end
        else begin
            phase<=phase==83?0:phase+1'b1;future_cursor<=future_cursor+1'b1;
            ph0<=phase;ph1<=ph0;write_phase<=ph1;read_phase<=write_phase;warm<={warm[1:0],1'b1};
            if(run) cursor<=cursor+1'b1;
            valid_q<=run?issue:0;first_q<=first;channel_q<=channel;
        end
    end
    wire [17:0] previous[0:2529],incoming[0:2529];
    wire [10145:0] old_states,next_states;
    neon_qc_recycling_check_state state_return(clk,run,cursor,next_states,old_states);
"""]
    if independent:
        lines[0]=lines[0].replace('[88:0] issue,first','[266:0] issue,first').replace('[88:0] retire','[266:0] retire').replace('[88:0] valid_q,first_q','[266:0] valid_q,first_q')
    if layout.get('pinned_helper_reads'):
        lines[0]=lines[0].replace('[0:2529]',f'[0:{len(profiles)-1}]')
    revisit=layout.get('schedule',{}).get('visit_clocks',1176)
    if revisit!=1176: lines[0]=lines[0].replace('neon_qc_recycling_check_state state_return',f'neon_qc_recycling_check_state #(.REVISIT({revisit})) state_return')
    # Reuse one shift chain for all requests at successive depths of a source pin.
    max_delay=defaultdict(int)
    for kind,source,depth in delays: max_delay[kind,source]=max(max_delay[kind,source],depth)
    for (kind,source),depth in sorted(max_delay.items()):
        before=value(kind,source,0)
        for d in range(1,depth+1):
            label=f'{kind}_{source}_{d}'
            lines.append(f'    (* shreg_extract="no" *) reg [17:0] {label};always @(posedge clk) {label}<={before};')
            before=label
    binary=[i for i,entries in sorted(produced.items()) if len(set(entries)-{None})==2]
    # Five CARRY8s implement eighteen independent selects. Distribute the
    # bounded population across the fabric rather than spending every carry
    # site in the first few memory partitions.
    selected=set(binary[n*len(binary)//1024] for n in range(1024)) if carry_writes and len(binary)>=1024 else set(binary) if carry_writes else set()
    placements=[];connections=[]
    for i in range(len(profiles)):
        expression=mux(produced[i],"write_phase")
        if i in selected:
            choose=re.fullmatch(r'\((at_phase\(84\'h[0-9a-f]+,write_phase\))\?([^?]+):((?:updated\[\d+\+:18\]|wr_\d+_\d+))\)',expression)
            if not choose: raise ValueError('Unexpected binary data route '+str(i)+': '+expression)
            placements.append(f'    wire [17:0] selected{i};neon_qc267_carry_select #(.WIDTH(18)) route_write{i}({choose[1]},{choose[3]},{choose[2]},selected{i});')
            expression=f'selected{i}'
        connections.append(f'    assign incoming[{i}]={expression};')
    lines.extend(placements+connections)
    for j,b in enumerate(layout['blocks']):
        width=10 if b['primitive']=='RAMB18E2' else 11
        if len(b['ports'])!=2: raise ValueError('Unassigned physical block port')
        ids=[]
        for i,base,_ in b['ports']:
            mapping=5 if joint_orbits else 4 if local_memory else 2 if independent else 1
            lines.append(address_instance(i,width,base,profiles[i],mapping));ids.append(i)
        a,bp=ids;module='neon_qc_recycling_ram' if width==10 else 'neon_qc_recycling_deep'
        lines.append(f'    {module} bram{j}(clk,run,a{a},a{bp},incoming[{a}],incoming[{bp}],previous[{a}],previous[{bp}]);')
    for j,u in enumerate(layout['ultra']+layout.get('paired',[])):
        is_ultra=j<len(layout['ultra'])
        read_high=[0]*PERIOD;lo=u['low'];mask=int(u['high_phases'],16)
        for p in range(PERIOD): read_high[(p+lo)%PERIOD]=(mask>>p)&1
        ids=[i for i,_,_ in u['fields']]
        n=4 if is_ultra else 2
        macro='neon_qc_recycling_wide_ram' if j in short_banks else 'neon_qc_recycling_ultra' if is_ultra else 'neon_qc_recycling_pair_ram'
        pack=','.join(reversed([f'incoming[{i}]' for i in ids]+["18'd0"]*(n-len(ids))))
        lines.append(f"    wire [{18*n-1}:0] u{j}; {macro} #(.LOW({lo}),.LONG_READ({literal(read_high,1)})) u_bank{j}(clk,run,phase,future_cursor,{{{pack}}},u{j});")
        for k,i in enumerate(ids): lines.append(f'    assign previous[{i}]=u{j}[{18*k}+:18];')
    for u in range(89):
        lines.append(f'    wire [521:0] operands{u};')
        for e in range(29):
            pin=29*u+e
            select=mux(consumed[pin],'read_phase')
            if any(wrap[pin]):
                enable=f'first_q[{u}]'
                at_first='1\'b1'
                if not all(flag or not deg or e>=deg for flag,deg in zip(wrap[pin],degrees[u])):
                    at_first=f'at_phase({literal(wrap[pin],1)},read_phase)'
                    enable+=f' && {at_first}'
                if independent:
                    bits=','.join(f'{{6{{first_q[{3*u+j}]}}}}' for j in (2,1,0))
                    lines.append(f"    wire [17:0] mask{pin} = ({at_first}) ? {{{bits}}} : 18'd0;")
                    select=f'(channel_q[{18*pin}+:18]&mask{pin})|(({select})&~mask{pin})'
                else: select=f'({enable})?channel_q[{18*pin}+:18]:{select}'
            lines.append(f'    assign operands{u}[{18*e}+:18]={select};')
        active={n for n in degrees[u] if n}
        degree=("1'b1" if active=={29} else "1'b0") if len(active)==1 else f'at_phase({literal([n==29 for n in degrees[u]],1)},read_phase)'
        cap=sum((column_degree[col]>3)<<e for e,(col,_) in enumerate(rows[u//3])) if u<87 else 2**29-1
        if independent:
            val,first,retired=(f'{v}[{3*u}+:3]' for v in ('valid_q','first_q','retire'))
        else:
            val,first,retired=f'{{3{{valid_q[{u}]}}}}',f'{{3{{first_q[{u}]}}}}',f'done{u}'
            lines.append(f'    wire [2:0] {retired};assign retire[{u}]={retired}[0];')
        ranking=',.CARRY_RANK(1)' if carry_rank else ''
        lines.append(f"    neon_qc_recycling_triplet #(.CAP_EDGES(29'h{cap:x}){ranking}) unit{u}(clk,rst,{val},{first},{degree},operands{u},old_states[{114*u}+:114],{retired},updated[{522*u}+:522],next_states[{114*u}+:114]);")
    (work/TOP).write_bytes(('\n'.join(lines)+'\nendmodule\n').encode())


def vectors(work,independent,epochs=None):
    driver='tools/wp2_qc_recycling_awgn.cpp'
    _,compiler,env,exe=build([driver],driver=driver,flags=[f'-DNEON_QC_VISIT={84*epochs}'] if epochs else [])
    shutil.copyfile(work/'geometry.bin',compiler/'geometry.bin')
    source,fixture=received_fixture(epochs)
    for name,sha in fixture.items():
        if digest(source/name)!=sha: raise ValueError('Invalid frozen receive fixture')
        shutil.copyfile(source/name,compiler/name)
    subprocess.run([str(exe),'--independent-trace' if independent else '--rtl-trace'],cwd=compiler,env=env,check=True)
    with (compiler/'rtl-events.bin').open('rb') as f,(work/'events.hex').open('w',encoding='ascii',newline='\n') as target:
        for _ in range((9 if independent else 7)*7424):
            if independent:
                t,u,n,valid,first,*items=struct.unpack('<63i',f.read(252))
            else:
                t,u,n,first,*items=struct.unpack('<62i',f.read(248))
                valid=7;first=7 if first else 0
            def bus(data): return sum(v<<(18*k) for k,v in enumerate(data))
            target.write(f'{t} {u} {n} {valid} {first} {bus(items[:29]):x} {bus(items[29:]):x}\n')
        if f.read(1): raise ValueError('Unexpected trailing checks')
    return fixture


def terminal_map(work,epochs):
    folder,fixture=received_fixture(epochs)
    ids=(0,5,1);starts=(0,2,1);visit=84*epochs if epochs else 1176
    stops=(folder/'ordered.bin').read_bytes()
    with (work/'geometry.bin').open('rb') as f:
        _,ports=struct.unpack('<ii',f.read(8));f.seek(ports*4*(1+3*84),1)
        clocks=array('i');clocks.fromfile(f,2*7424)
        pins=array('i');pins.fromfile(f,7*29*7424)
    rows=[];seen=set();inverse=pow(257,-1,58112)
    for c in range(7424):
        addresses=0
        for e in range(29):
            k=7*(29*c+e);v=pins[k]
            if 0<=v<58112 and pins[k+6]==1:
                outer=(inverse*v)%58112
                if outer in seen: raise ValueError('Duplicated terminal readout position')
                seen.add(outer);addresses|=(1+outer)<<(16*e)
        if addresses:
            for j,seq in enumerate(ids):
                t=visit*(starts[j]+stops[seq]-1)+clocks[2*c]+7
                rows.append((t,clocks[2*c+1],j,addresses))
    if len(seen)!=58112: raise ValueError('Incomplete real terminal variable inventory')
    with (work/'terminal-map.hex').open('w',encoding='ascii',newline='\n') as f:
        for t,u,j,bits in sorted(rows): f.write(f'{t} {u} {j} {bits:x}\n')
    if digest(folder/'terminal.bin')!=fixture['terminal.bin']: raise ValueError('Changed terminal reference')
    tx=(folder/'terminal.bin').read_bytes()
    (work/'terminal-app.bin').write_bytes(b''.join(tx[3536*i+8:3536*i+3532] for i in range(4)))


def check_terminal(work,epochs):
    folder,fixture=received_fixture(epochs)
    if digest(folder/'outer.bin')!=fixture['outer.bin']: raise ValueError('Changed independent outer reference')
    bits=(folder/'outer.bin').read_bytes()
    rows=(work/'physical-outer.hex').read_text().splitlines()
    if len(rows)!=171: raise ValueError('Incorrect number of received outer constituents')
    binary=bytes.maketrans(bytes((0,1)),b'01')
    for slot,seq in enumerate((0,5,1)):
        block=bits[58112*seq:58112*(seq+1)]
        for g in range(57):
            expected=int(block[1023*g:1023*(g+1)].translate(binary)[::-1],2)
            if int(rows[57*slot+g],16)!=expected: raise ValueError(f'Observed hard data changed at word {seq} BCH {g}')
    if digest(work/'physical-app.bin')!=digest(work/'terminal-app.bin'): raise ValueError('Changed actual handshaken payload')


def main(mode,independent,paired=False,local_memory=False,epochs=None,pinned=False,terminal=False,joint_orbits=False,pair_slack=8,carry_rank=False,tapped_updates=False,carry_writes=False):
    layout_file,plan=physical_layout(paired,epochs,pinned,pair_slack)
    delay='' if pair_slack==8 else f'delay{pair_slack}-'
    name='wp2-qc-recycling-inner-'+(f'layer{epochs}-' if epochs else '')+delay+('pinned-' if pinned else '')+('joint-' if joint_orbits else '')+('carry-' if carry_rank else '')+('local-' if local_memory else '')+('paired-' if paired else '')+('independent-' if independent else '')+('terminal-' if terminal else '')+mode
    tb='sim/tb_qc_recycling_inner.sv'
    native_rtl=RTL+(['rtl/qc_recycling_pair_ram.sv'] if paired else [])
    if local_memory: native_rtl+=['rtl/qc_recycling_wide_ram.sv']
    if joint_orbits: native_rtl+=['rtl/qc267_joint_orbit.sv']
    if carry_rank: native_rtl+=['rtl/qc267_min_merge.sv']
    files=native_rtl+[tb,plan,'tools/wp2_qc_recycling_inner.py','tools/wp2_qc_recycling_awgn.cpp','tools/wp2_qc_recycling_awgn.py','tools/wp2_qc_recycling_paired.py',
        'tools/wp2_qc_recycling_fabric.py','tools/wp2_qc_recycling_control.py','results/wp2-qc-base.txt']
    if local_memory: files+=['tools/wp2_qc_recycling_front.py']
    if terminal: files+=BACKEND_RTL+['sim/qc_sample_terminal.sv']
    if tapped_updates:
        name=name.replace('carry-','carry-tapped-')
        files+=['rtl/qc267_tapped_add.sv']
    if carry_writes: name=name.replace('tapped-','tapped-routes-')
    work=stage(name,files)
    if tapped_updates: map_tapped_updates(work)
    layout=json.loads(layout_file.read_bytes());write_geometry(work,layout);generate(work,layout,independent,local_memory,joint_orbits,carry_rank,carry_writes)
    if mode=='prepare':
        print(work,flush=True)
        return
    glbl=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
    extra=['-d','NEON_QC_TERMINAL',*[f for f in BACKEND_RTL if f.endswith('.sv')],'sim/qc_sample_terminal.sv'] if terminal else []
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*extra,*native_rtl,TOP,tb,str(glbl)],work,'compile.txt')
    if mode=='compile': return
    fixture=vectors(work,independent,epochs)
    if terminal: terminal_map(work,epochs)
    bench='tb_qc_recycling_independent' if independent else 'tb_qc_recycling_inner'
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps',bench,'glbl','-s','feedback'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['feedback','-R'],work,'sim.txt')
    if 'NEON_CYCLIC_INNER_PASS checks=155904 edges=4462080' not in (work/'sim.txt').read_text(errors='replace'):
        raise ValueError((work/'sim.txt').read_text(errors='replace')[-1400:])
    logs=['compile.txt','elab.txt','sim.txt','events.hex','geometry.bin']
    record=dict(source='Native XSim, 267 check lanes with all posterior and check-state banks connected on the frozen graph',
             seed=28570723,observed_words=[0,5,1],iterations_exercised_per_word=7,scalar_checks=155904,
             checked_posterior_updates=4462080,posterior_uram=len(layout['ultra'])-(12 if local_memory else 0),check_state_uram=141,
             posterior_ramb18=sum(b['primitive']=='RAMB18E2' for b in layout['blocks'])+len(layout.get('paired',[])),
             posterior_ramb36=sum(b['primitive']=='RAMB36E2' for b in layout['blocks'])+(12 if local_memory else 0),layout_sha256=digest(layout_file),
             word_start_visits=([0,2,1] if independent else [0,0,0]),local_status_per_word=independent,
             mismatches=0,external_operands='received channel samples on first use only',received_fixture_sha256=fixture,
             excludes='admission/initial LLR memory, stop scheduler, hard-decision egress, BCH, CRC and application rate')
    if terminal:
        if 'NEON_CYCLIC_TERMINAL_PASS captured=174336 bch=114 frames=4 bytes=14096' not in (work/'sim.txt').read_text(errors='replace'):
            raise ValueError('Missing actual terminal handshakes')
        check_terminal(work,epochs)
        record.update(actual_final_outer_bits=174336,bch_constituents_consumed=114,crc_sequence_fec_accepted=4,
                      application_bytes=14096,application_byte_mismatches=0,application_port_rate_qualified=False,
                      excludes='on-chip raw ingress, streaming sign collector and stop scheduling, continuous application throughput')
        logs+=['terminal-map.hex','terminal-app.bin','physical-app.bin','physical-outer.hex']
    publish(name,work,files+[TOP],logs,record)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__);parser.add_argument('mode',choices=('prepare','compile','xsim'))
    parser.add_argument('--independent',action='store_true',help='stagger the three word lifetimes and use logic-only address descriptors')
    parser.add_argument('--paired',action='store_true',help='use shared 36-bit block-RAM words and the earlier final layer')
    parser.add_argument('--local-memory',action='store_true',help='exchange twelve short RAMs with the ingress and use incremental regular addresses')
    parser.add_argument('--permuted-epochs',type=int,choices=range(8,15))
    parser.add_argument('--pin-helper',action='store_true')
    parser.add_argument('--joint-orbits',action='store_true')
    parser.add_argument('--carry-rank',action='store_true')
    parser.add_argument('--tapped-updates',action='store_true',help='use the validated spare carry taps for all signed check updates')
    parser.add_argument('--pair-slack',type=int,default=8,help='maximum local port retiming on each side in clocks')
    parser.add_argument('--terminal',action='store_true',help='sample real final pins; pass the first two received words through BCH, CRC and the application port')
    parser.add_argument('--carry-writes',action='store_true',help='use at most 5120 additional carry sites for fixed binary posterior routes')
    args=parser.parse_args()
    if args.carry_writes: args.tapped_updates=True
    local=bool(args.local_memory or args.permuted_epochs or args.joint_orbits)
    main(args.mode,args.independent or args.paired or local or args.terminal,args.paired or local,local,args.permuted_epochs,args.pin_helper,args.terminal,args.joint_orbits,args.pair_slack,args.carry_rank or args.tapped_updates,args.tapped_updates,args.carry_writes)

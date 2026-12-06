"""Build QC syndromes directly from the staggered final posterior signs."""
from argparse import ArgumentParser
from array import array
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re
import struct
from zipfile import ZipFile

from common import DEFAULT_BIN,ROOT,digest,run_synthesis,run_tool,stage
from wp2_hardware import publish
from wp2_qc267_geometry import LEAD
from wp2_qc_batch_impl import utilization
from wp2_qc_recycling_awgn import physical_layout,write_geometry
from wp2_qc_recycling_fabric import PERIOD,cyclic_graph


GENERATED='rtl/qc267_stream_checks.sv'
DELAY='rtl/qc267_tile_ingress.sv'
BENCH='sim/tb_qc267_stream_checks.sv'
TCL='vivado/qc267_stream_checks.tcl'
LATENCY=2


def producers(schedule):
    rows,_=cyclic_graph(schedule['layer_order'])
    last={};same_phase=Counter()
    for r,edges in enumerate(rows):
        start=schedule['starts'][r]
        helper_phase=(start+20)%21
        helper=87+same_phase[helper_phase]
        same_phase[helper_phase]+=1
        for e,(column,shift) in enumerate(edges):
            last[column]=r,e,shift,helper
    return last


def lifted_index(phase,role):
    return 64*(phase//21)+(63 if role==3 else 3*(phase%21)+role)


def routes(schedule):
    original,_=cyclic_graph()
    last=producers(schedule)
    multiplier=schedule['lift_multiplier']
    origin=LEAD+max(schedule['starts'])+84+8+1
    graph={};taps=defaultdict(set)
    for r,edges in enumerate(original):
        for role in range(4):
            by_epoch=defaultdict(dict)
            for edge,(column,target_shift) in enumerate(edges):
                src,e,final_shift,helper=last[column]
                delta=multiplier*(target_shift-final_shift)-schedule['rotations'][src]
                for p in range(84):
                    if role==3 and p%21!=20: continue
                    index=(lifted_index(p,role)+delta)%256
                    quarter,within=divmod(index,64)
                    local=3 if within==63 else within%3
                    produced=LEAD+schedule['starts'][src]+8+21*quarter+min(20,within//3)
                    lag=origin+p-produced
                    if lag<0: raise ValueError('Requested sign precedes its final producer')
                    epoch,delay=divmod(lag,84)
                    pin=29*(helper if local==3 else 3*src+local)+e
                    taps[pin].add(delay)
                    by_epoch[epoch].setdefault(edge,{})[(origin+p)%84]=pin,delay
            graph[r,role]=by_epoch
    return origin,graph,taps


def write_stream(work,schedule):
    origin,graph,taps=routes(schedule)
    lines=['module neon_qc267_stream_checks(input wire clk,input wire [6:0] phase,',
           '    input wire [7742:0] signs,output wire [347:0] checks);']
    for pin,depths in sorted(taps.items()):
        prior=f'signs[{3*pin}+:3]';last_depth=0
        for depth in sorted(depths):
            label=f'tap{pin}_{depth}'
            lines.append(f'    wire [2:0] {label};')
            if depth:
                lines.append(f'    neon_qc267_tile_delay #(.WIDTH(3),.D({depth-last_depth})) '
                             f'd{pin}_{depth}(clk,{prior},{label});')
            else: lines.append(f'    assign {label}={prior};')
            prior=label;last_depth=depth
    selects={}
    def choose(values):
        # The fourth lift is present only at the end of each quarter.
        # In those four valid slots its selection is completely specified.
        options=Counter(v for v in values if v is not None)
        default=options.most_common(1)[0][0]
        values=[default if v is None else v for v in values]
        def tree(choices):
            if len(choices)==1: return choices[0]
            split=len(choices)//2
            lower=choices[:split]
            mask=sum(1<<p for p,v in enumerate(values) if v in lower)
            if mask not in selects:
                index=len(selects);selects[mask]=f'sel{index}'
                lines.append(f"    localparam [83:0] SEL{index}=84'h{mask:021x};"
                             f"wire sel{index}=SEL{index}[phase];")
            return f'({selects[mask]} ? {tree(lower)} : {tree(choices[split:])})'
        return tree(list(options))
    for (r,role),epochs in graph.items():
        parts={}
        for epoch,edges in sorted(epochs.items()):
            terms=[]
            prefix=f'r{r}v{role}e{epoch}'
            for edge,entries in edges.items():
                values=[]
                for t in range(84):
                    if t in entries:
                        pin,delay=entries[t];values.append(f'tap{pin}_{delay}')
                    elif role==3 and (t-origin)%21!=20: values.append(None)
                    else: values.append("3'd0")
                terms.append(choose(values))
            partial=[]
            for i in range(0,len(terms),6):
                name=prefix+f'g{i//6}'
                lines.append(f'    reg [2:0] {name};always @(posedge clk) {name}<='+' ^ '.join(terms[i:i+6])+';')
                partial.append(name)
            name=prefix+'q'
            lines.append(f'    reg [2:0] {name};always @(posedge clk) {name}<='+' ^ '.join(partial)+';')
            parts[epoch]=name
        # Add each older epoch before delaying its accumulated parity. There
        # is one long delay per row and lift, independent of its edge count.
        previous=parts[max(parts)]
        for e in range(max(parts)-1,-1,-1):
            delayed=f'r{r}v{role}history{e}'
            lines.append(f'    wire [2:0] {delayed};neon_qc267_tile_delay #(.WIDTH(3),.D(84)) '
                         f'hold_{delayed}(clk,{previous},{delayed});')
            previous=delayed
            if e in parts:
                previous=delayed+'sum';lines.append(f'    wire [2:0] {previous}={delayed}^{parts[e]};')
        lines.append(f'    assign checks[{3*(4*r+role)}+:3]={previous};')
    (work/GENERATED).write_text('\n'.join(lines)+'\nendmodule\n')
    return origin,dict(final_sign_streams=len(taps),short_taps=sum(map(len,taps.values())),
                       shared_phase_masks=len(selects),result_latency_clocks=LATENCY)


def fixture(work,layout,origin,terminal=False):
    with (work/'geometry.bin').open('rb') as f:
        _,ports=struct.unpack('<ii',f.read(8))
        f.seek(ports*4*(1+3*PERIOD),1)
        clocks=array('i');clocks.fromfile(f,2*7424)
        pins=array('i');pins.fromfile(f,7*29*7424)
    sequence=ROOT/'sim/vectors/qc267-superframes.zip'
    manifest=json.loads(sequence.with_suffix('.json').read_bytes())
    if digest(sequence)!=manifest['bundle_sha256']: raise ValueError('Changed received superframes')
    with ZipFile(sequence) as bundle:
        raw=bundle.read('adaptive-q4.bin')
    if sha256(raw).hexdigest()!=manifest['files']['adaptive-q4.bin']['sha256']: raise ValueError('Changed input LLRs')
    words=[0,1,1<<65535]
    for j in range(21):
        block=raw[j*32768:(j+1)*32768]
        # LSB-first within each nibble pair. Eight signed input decisions per byte.
        hard=bytearray(8192)
        for n in range(65536): hard[n//8]|=((block[n//2]>>(4*(n%2)+3))&1)<<(n%8)
        words.append(int.from_bytes(hard,'little'))
    if terminal:
        # A clean outer payload with a parity-only inner error, and a
        # single bad bit in the last shortened BCH constituent, exercise
        # the two independent reasons for a sixth-round decision.
        for j in (5,7,9,14,17,20): words[j]=0
        words[6]=1<<65535
        words[10]=1<<((257*(56*1023+823))%58112)
    sets=len(words)//3;limit=origin+84*sets+LATENCY
    inputs=[0]*limit;expected=[0]*limit;valid=[0]*limit
    pin_events=[];coverage=set()
    for check in range(7424):
        off=7*29*check
        for e in range(29):
            v=pins[off+7*e]
            if v<0 or pins[off+7*e+6]!=1: continue
            if v in coverage: raise ValueError('Repeated final posterior')
            coverage.add(v);pin=29*clocks[2*check+1]+e
            pin_events.append((LEAD+8+clocks[2*check],pin,v))
    if len(coverage)!=65536: raise ValueError('Missing final posterior')
    edges,_=cyclic_graph();mask=(1<<256)-1;inverse=pow(layout['schedule']['lift_multiplier'],-1,256)
    for cohort in range(sets):
        cohort_words=words[3*cohort:3*cohort+3];base=84*cohort
        bit_words=[w.to_bytes(8192,'little') for w in cohort_words]
        for time,pin,bit in pin_events:
            inputs[base+time]|=sum(((b[bit//8]>>(bit%8))&1)<<j for j,b in enumerate(bit_words))<<(3*pin)
        for j,word in enumerate(cohort_words):
            columns=[word>>(256*c)&mask for c in range(256)]
            for r,row in enumerate(edges):
                parity=0
                for c,s in row: parity^=((columns[c]>>s)|(columns[c]<<(256-s)))&mask
                for p in range(84):
                    time=origin+base+p+LATENCY
                    for role in range(4 if p%21==20 else 3):
                        z=inverse*lifted_index(p,role)%256
                        pos=3*(4*r+role)+j
                        expected[time]|=((parity>>z)&1)<<pos
                        valid[time]|=1<<pos
    if terminal: return inputs,words,expected
    with (work/'stream.hex').open('w',encoding='ascii') as f:
        for i,m,v in zip(inputs,valid,expected): f.write(f'{i:x} {m:x} {v:x}\n')
    return dict(words=len(words),cohorts=sets,checked_syndrome_bits=sum(m.bit_count() for m in valid))


def main(mode):
    name='wp2-qc267-stream-checks-'+mode
    files=['tools/wp2_qc267_stream_checks.py','tools/wp2_qc267_geometry.py','tools/wp2_qc_recycling_awgn.py',
           'tools/wp2_qc_recycling_fabric.py','results/wp2-qc-base.txt',DELAY]
    files+=[BENCH,'sim/vectors/qc267-superframes.json'] if mode=='xsim' else [TCL,'vivado/internal-clock.xdc']
    work=stage(name,files)
    path,_=physical_layout(True,12,True);layout=json.loads(path.read_bytes())
    origin,geometry=write_stream(work,layout['schedule'])
    if mode=='xsim':
        write_geometry(work,layout);counts=fixture(work,layout,origin)
        run_tool(DEFAULT_BIN,'xvlog',['--sv',DELAY,GENERATED,BENCH],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_stream_checks','-s','stream'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['stream','-R'],work,'sim.txt')
        raw=(work/'sim.txt').read_text()
        mark=re.search(r'QC267_STREAM_PASS bits=(\d+)',raw)
        if not mark or int(mark[1])!=counts['checked_syndrome_bits']: raise ValueError(raw[-1200:])
        logs=['compile.txt','elab.txt','sim.txt','stream.hex','geometry.bin']
        source='Native XSim, staggered final sign pins compared against the independent natural-order parity matrix'
        counts['mismatches']=0
    else:
        retries=run_synthesis(work,TCL,[])
        counts=dict(resources=utilization(work/'utilization.rpt'))
        source='Vivado 2019.1 synthesis of complete streaming QC parity over all three independent word slots'
        logs=['native.txt','utilization.rpt','stream.dcp',*retries]
    publish(name,work,[*files,GENERATED],logs,dict(source=source,first_phase_offset=origin,geometry=geometry,**counts))


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__);parser.add_argument('mode',choices=['xsim','synth'])
    main(parser.parse_args().mode)

"""Align four lifts per column and merge parity in order of physical arrival."""
import argparse
from collections import defaultdict
import json
import re
from common import DEFAULT_BIN,ROOT,stage,run_synthesis,run_tool
from wp2_hardware import publish
from wp2_qc267_geometry import LEAD
from wp2_qc267_natural_bch import literal
from wp2_qc267_stream_checks import producers,fixture
from wp2_qc_recycling_awgn import physical_layout,write_geometry
from wp2_qc_recycling_fabric import cyclic_graph
from wp2_qc_batch_impl import utilization

RTL='rtl/qc267_quad_delay.sv'
GENERATED='rtl/qc267_quad_checks.sv'
TB='sim/tb_qc267_quad_checks.sv'
TCL='vivado/qc267_stream_checks.tcl'


def time_of(n):
    return (n//16)*21+(n%16)*21//16


def routes(schedule):
    pins=producers(schedule)
    graph,_=cyclic_graph()
    def raw(c,i):
        base=LEAD+schedule['starts'][pins[c][0]]+8
        return base+(i//64)*21+min(20,(i%64)//3)
    start={}
    for c in range(256):
        start[c]=next(b for b in range(640) if all(time_of(b+k)>=raw(c,4*k+3)+1 for k in range(64)))
    def edges(row,bias,h):
        out=[]
        for c,t in row:
            r,e,f,helper=pins[c]
            delta=(schedule['lift_multiplier']*(t-f)-schedule['rotations'][r]+4*bias+h)%256
            d,l=divmod(delta,4)
            out.append((start[c]+d,c,l,d))
        return sorted(out)
    chosen=[];all_routes={}
    for r,row in enumerate(graph):
        _,bias=min((max(v[0] for h in range(4) for v in edges(row,b,h)),b) for b in range(64))
        chosen.append(bias)
        for h in range(4): all_routes[r,h]=edges(row,bias,h)
    return pins,raw,start,chosen,all_routes


def generate(work,schedule):
    pins,raw,start,bias,edges=routes(schedule)
    end=max(edge[0] for row in edges.values() for edge in row)
    lines=['module neon_qc267_quad_checks(input wire clk,input wire [6:0] phase,input wire [7742:0] signs,',
           '    output wire [347:0] checks,output wire enable);']
    tick=[0]*84;number=[0]*84
    for k in range(64): tick[time_of(k)]=1;number[time_of(k)]=k
    lines+=[f'    localparam [83:0] TICKS={literal(tick,1)};assign enable=TICKS[phase];',
            f'    localparam [503:0] COUNTS={literal(number,6)};wire [5:0] n=COUNTS[6*phase+:6];']
    seen=set();gates={};delays={};serial=0
    def gate(mask):
        if mask not in gates:
            dest=f'mask{len(gates)}';gates[mask]=dest
            lines.append(f"    localparam [63:0] M{len(gates)}=64'h{mask:x};wire {dest}=M{len(gates)}[n];")
        return gates[mask]
    for c in range(256):
        r,e,_,help_pin=pins[c]
        for role in range(4):
            options=defaultdict(int)
            for k in range(64):
                i=4*k+role;within=i%64
                pin=29*(help_pin if within==63 else 3*r+within%3)+e
                delay=time_of(start[c]+k)-raw(c,i)
                tap=f'tap{pin}_{delay}'
                if (pin,delay) not in seen:
                    seen.add((pin,delay))
                    lines+= [f'    wire [2:0] {tap};neon_qc267_tile_delay #(.WIDTH(3),.D({delay})) d_{tap}(clk,signs[{3*pin}+:3],{tap});']
                options[tap]|=1<<((start[c]+k)%64)
            names=list(options);value=names[-1]
            for name in reversed(names[:-1]): value=f'({gate(options[name])}?{name}:{value})'
            lines.append(f'    wire [2:0] col{c}_{role}={value};')
    def later(src,distance):
        if not distance or src=="3'd0": return src
        key=(src,distance)
        if key not in delays:
            dest=f'hold{len(delays)}';delays[key]=dest
            lines.append(f'    wire [2:0] {dest};neon_qc267_quad_delay #(.D({distance})) d_{dest}(clk,enable,{src},{dest});')
        return delays[key]
    def xor(terms):
        nonlocal serial
        if not terms: return "3'd0"
        if len(terms)==1: return terms[0]
        serial+=1;dest=f'sum{serial}';lines.append(f'    wire [2:0] {dest}='+'^'.join(terms)+';')
        return dest
    for (r,h),row in edges.items():
        groups=defaultdict(lambda:[[],[]])
        for arrival,c,role,d in row:
            src=f'col{c}_{role}'
            if d==0: groups[arrival][0].append(src);continue
            switch=gate(sum(1<<k for k in range(64) if (k-start[c])%64<d))
            groups[arrival][0].append(f'({src}&{{3{{!{switch}}}}})')
            groups[arrival][1].append(f'({src}&{{3{{{switch}}}}})')
        paths=["3'd0","3'd0"];prev=min(groups)
        for arrival,(same,wrap) in sorted(groups.items()):
            for j,new in enumerate((same,wrap)):
                past=later(paths[j],arrival-prev)
                paths[j]=xor(([past] if past!="3'd0" else [])+new)
            prev=arrival
        joined=xor([paths[0],later(paths[1],64)])
        lines.append(f'    assign checks[{3*(4*r+h)}+:3]={later(joined,end-prev)};')
    lines.append('endmodule');(work/GENERATED).write_text('\n'.join(lines)+'\n')
    return dict(end=end,first_physical_clock=time_of(end),last_physical_clock=time_of(end+63),
                row_rotations=bias,delay_vectors=len(delays),physical_taps=len(seen),phase_masks=len(gates))


def main(mode):
    name='wp2-qc267-quad-checks-'+mode;old='rtl/qc267_tile_ingress.sv'
    files=[RTL,old,TB,TCL,'vivado/internal-clock.xdc','tools/wp2_qc267_quad_checks.py',
           'tools/wp2_qc267_stream_checks.py','tools/wp2_qc267_geometry.py','tools/wp2_qc_recycling_awgn.py',
           'tools/wp2_qc267_natural_bch.py','results/wp2-qc-base.txt','sim/vectors/qc267-superframes.json']
    work=stage(name,files);layout=json.loads(physical_layout(True,10,True,24)[0].read_bytes())
    geo=generate(work,layout['schedule']);files.append(GENERATED)
    if mode=='xsim':
        write_geometry(work,layout);snap=LEAD+max(layout['schedule']['starts'])+84+8+1
        inputs,words,_=fixture(work,layout,snap,terminal=True)
        graph,_=cyclic_graph();inv=pow(layout['schedule']['lift_multiplier'],-1,256)
        expected={};colmask=(1<<256)-1
        for w,word in enumerate(words):
            cohort,lane=divmod(w,3)
            for r,row in enumerate(graph):
                check=0
                for c,s in row:
                    col=(word>>(256*c))&colmask
                    check^=((col>>s)|(col<<(256-s)))&colmask
                for k in range(64):
                    t=time_of(64*cohort+geo['end']+k)
                    v=expected.get(t,0)
                    for h in range(4):
                        z=(inv*(4*(k+geo['row_rotations'][r])+h))%256
                        v|=((check>>z)&1)<<(3*(4*r+h)+lane)
                    expected[t]=v
        with (work/'quad.hex').open('w') as f:
            for t in range(max(expected)+1): f.write(f'{inputs[t] if t<len(inputs) else 0:x} {int(t in expected)} {expected.get(t,0):x}\n')
        run_tool(DEFAULT_BIN,'xvlog',['--sv',old,RTL,GENERATED,TB],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_quad_checks','-s','quad'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['quad','-R'],work,'sim.txt')
        log=(work/'sim.txt').read_text(errors='replace')
        if 'QC267_QUAD_CHECKS_PASS bits=178176' not in log: raise ValueError(log[-1300:])
        logs=['compile.txt','elab.txt','sim.txt','geometry.bin','quad.hex']
        result=dict(source='Native XSim of four-lift physical parity versus the independent natural QC matrix',words=24,checked_syndrome_bits=178176,mismatches=0)
    else:
        script=(work/TCL).read_text().replace('rtl/qc267_stream_checks.sv',RTL+' '+GENERATED).replace('-top neon_qc267_stream_checks','-top neon_qc267_quad_checks')
        (work/TCL).write_text(script)
        logs=run_synthesis(work,TCL,[])+['native.txt','utilization.rpt','stream.dcp']
        result=dict(source='Vivado 2019.1 synthesis of exact four-lift QC parity for three independent lanes',resources=utilization(work/'utilization.rpt'))
    publish(name,work,files,logs,{**result,'geometry':geo})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('mode',choices=['xsim','synth'])
    main(parser.parse_args().mode)

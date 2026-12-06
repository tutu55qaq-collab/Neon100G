"""Receive 512 natural-order hard bits and read eight bits for each of 57 BCH words."""
import argparse
from collections import defaultdict
import json
import re
from zipfile import ZipFile

from common import DEFAULT_BIN, ROOT, digest, run_synthesis, run_tool, stage
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization


RTL='rtl/qc267_natural_bch.sv'
TABLES='rtl/qc267_natural_tables.svh'
ROWS='rtl/qc267_natural_rows.mem'
TB='sim/tb_qc267_natural_bch.sv'
TCL='vivado/qc267_natural_bch.tcl'
K=58112


def literal(values,width):
    bits=sum(v<<(i*width) for i,v in enumerate(values))
    return f"{len(values)*width}'h{bits:x}"


def lookup(name,values,width):
    lines=[f'function automatic [{width-1}:0] {name}(input integer n);','    case(n)']
    lines.extend(f"        {i}:{name}={width}'d{v};" for i,v in enumerate(values) if v)
    lines.extend([f'        default:{name}=0;endcase','endfunction'])
    return lines


def tables(work):
    regular=[[[0]*128 for _ in range(2)] for _ in range(32)]
    extras=defaultdict(list);meta=[[0]*5 for _ in range(57)]
    masks=[[0]*128 for _ in range(57)]
    positions=set()
    for g in range(57):
        for t in range(128):
            bank=(g+t)%32
            addresses={}
            for j in range(8):
                i=(8*t+j+9*g)%1024
                k=1023*g+i
                if i>=1023 or k>=K: continue
                c,z=divmod((257*k)%K,256)
                if z!=8*bank+j or k in positions: raise ValueError('Nonuniform bank assignment')
                positions.add(k);masks[g][t]|=1<<j
                a=(c-j)%227
                addresses[a]=addresses.get(a,0)|(1<<j)
            choices=list(addresses)
            regular[bank][g//32][t]=choices[0] if choices else 0
            if len(choices)>1:
                if len(choices)!=2 or meta[g][4]: raise ValueError('Unexpected second exception')
                extra=choices[1];idx=len(extras[bank]);extra_tick,port=divmod(idx,2)
                extras[bank].append(extra)
                meta[g]=[t,bank,port,extra_tick,addresses[extra]]
    if len(positions)!=K: raise ValueError('Natural BCH mapping lost live bits')
    lead=max((len(v)+1)//2 for v in extras.values())
    if any(tick>126 for tick,_,_,_,patch in meta if patch):
        raise ValueError('The next exception write would overlap a live output byte')
    lines=[f'localparam PREFETCH={lead};']
    row_words=[0]*256
    for bank in range(32):
        for port in range(2):
            pre=[extras[bank][n] if n<len(extras[bank]) else 0 for n in range(port,2*lead,2)]
            rom=pre+regular[bank][port]
            for phase,addr in enumerate(rom): row_words[phase]|=addr<<(16*bank+8*port)
    (work/ROWS).write_text(''.join(f'{w:0128x}\n' for w in row_words))
    lines+=['function automatic [7:0] natural_keep(input integer g,input [6:0] t);','    case(g)']
    for g,row in enumerate(masks):
        lines.append(f'        {g}:begin localparam [1023:0] mask={literal(row,8)};natural_keep=mask[8*t+:8];end')
    lines+=['        default:natural_keep=0;endcase','endfunction']
    for i,(name,w) in enumerate([('tick',7),('bank',5),('port',1),('cycle',7),('mask',8)]):
        lines+=lookup('exception_'+name,[row[i] for row in meta],w)
    lines+=['function automatic [7:0] natural_back_row(input integer b,port_id,input [5:0] g,input half);',
            '    case(2*b+port_id)']
    for bank in range(32):
        for port in range(2):
            values=[]
            for group in range(57):
                for half in range(2):
                    start=((1023*group+20)//8)*8+512*half
                    q=start//256+(bank<(start%256)//8)+port
                    values.append((30*q+8*bank)%227)
            lines.append(f'        {2*bank+port}:begin localparam [911:0] rows={literal(values,8)};'
                         'natural_back_row=rows[8*{g,half}+:8];end')
    lines+=['        default:natural_back_row=0;endcase','endfunction']
    (work/TABLES).write_text('\n'.join(lines)+'\n')
    return dict(banks=32,ticket_halves=2,logical_tickets=16,prefetch_cycles=lead,scan_cycles=128,
                valid_bits=K,exception_bytes=sum(map(len,extras.values())))


def fixture(work,count):
    sequence=ROOT/'sim/vectors/qc267-superframes.zip'
    manifest=json.loads(sequence.with_suffix('.json').read_bytes())
    if digest(sequence)!=manifest['bundle_sha256']: raise ValueError('Changed frozen receive vectors')
    with ZipFile(sequence) as bundle: soft=bundle.read('adaptive-q4.bin')
    with (work/'natural.hex').open('w') as src,(work/'striped.hex').open('w') as expected:
        for word in range(count):
            raw=soft[32768*word:32768*(word+1)]
            hard=[(raw[i//2]>>(3+4*(i%2)))&1 for i in range(K)]
            for pos in range(0,K,512):
                bits=sum(x<<j for j,x in enumerate(hard[pos:pos+512]))
                src.write(f'{bits:0128x}\n')
            # Independent direct indexing, without the bank or diagonal address tables.
            for t in range(128):
                bits=0
                for g in range(57):
                    for j in range(8):
                        i=(9*g+8*t+j)%1024;k=1023*g+i
                        if i<1023 and k<K: bits|=hard[(257*k)%K]<<(8*g+j)
                expected.write(f'{bits:0114x}\n')


def main(mode):
    name='wp2-qc267-natural-bch-single-patch-'+mode
    files=[RTL,TB,TCL,'vivado/internal-clock.xdc','tools/wp2_qc267_natural_bch.py']
    work=stage(name,files)
    mapping=tables(work);files.extend([TABLES,ROWS])
    if mode=='xsim':
        fixture(work,35)
        run_tool(DEFAULT_BIN,'xvlog',['--sv',RTL,TB],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_natural_bch','-s','natural'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['natural','-R'],work,'sim.txt')
        m=re.search(r'QC267_NATURAL_PASS words=35 bytes=(\d+) held=(\d+) idle=(\d+)',(work/'sim.txt').read_text())
        if not m: raise ValueError((work/'sim.txt').read_text()[-1400:])
        result=dict(source='Native XSim from 512-bit natural-order hard inputs to 57 simultaneous BCH bytes',
                    geometry=mapping,words=35,checked_natural_positions=35*K,checked_output_bytes=int(m[1]),
                    held_output_clocks=int(m[2]),input_idle_clocks=int(m[3]),mismatches=0,application_port_measured=False)
        logs=['compile.txt','elab.txt','sim.txt','natural.hex','striped.hex']
    else:
        logs=run_synthesis(work,TCL,[])+['native.txt','synthesized.rpt','utilization.rpt','route.rpt','timing.rpt','internal-paths.txt','internal-setup.rpt','internal-hold.rpt','drc.rpt','natural.dcp']
        margins=dict(line.split() for line in (work/'internal-paths.txt').read_text().splitlines())
        result=dict(source='Vivado 2019.1 SLR2 place and route of the complete 16-slot natural-order gatherer',
                    geometry=mapping,resources=utilization(work/'utilization.rpt'),internal_ns=margins,
                    application_port_measured=False)
    publish(name,work,files,logs,result)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=('xsim','ooc'));main(p.parse_args().mode)

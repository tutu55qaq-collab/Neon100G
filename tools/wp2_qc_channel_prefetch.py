"""Check and implement the first-pass 256-lift input banks for the wide QC engine."""
import argparse
from collections import Counter
import json
import random

from common import DEFAULT_BIN, ROOT, digest, run_synthesis, run_tool, stage, write_plan
from ooc import read_metrics
from wp2_hardware import XDC, publish
from wp2_qc_batch_impl import utilization
from wp2_qc_link_banks import allocation


# Exact cover of the 29 operand banks by eight sets with 32 natural columns
# apiece. The one-entry write queue in every set is checked below.
GROUPS=((3,17,27),(14,23,24),(12,16,20),(4,5,13,19),
        (10,15,18),(8,21,25,28),(0,11,22,26),(1,2,6,7,9))
MAP='rtl/qc_prefetch_map.svh'
COLUMNS='rtl/qc_prefetch_columns.mem'
READS='rtl/qc_prefetch_reads.mem'
RTL='rtl/qc_channel_prefetch.sv'
PLAN='results/wp2-qc-channel-prefetch.json'


def layout(emit=False):
    rows,edges=allocation()
    first=[min((e for e in edges if e['column']==c),key=lambda e:e['consumer']) for c in range(256)]
    owner={b:g for g,banks in enumerate(GROUPS) for b in banks}
    if sorted(owner)!=list(range(29)): raise ValueError('Missing or repeated physical input bank')
    columns=[]; bank_sizes=Counter()
    scheduled=[[[] for _ in GROUPS] for _ in rows]
    for col,e in enumerate(first):
        layer,b=e['consumer'],e['bank']
        c,shift=rows[layer][e['read_edge']]
        if c!=col: raise ValueError('Natural column mismatch')
        group=owner[b];slot=bank_sizes[group];bank_sizes[group]+=1
        columns.append(group<<13 | slot<<8 | shift)
        scheduled[layer][group].append((b,slot))
    if list(sorted(bank_sizes.values()))!=[32]*8: raise ValueError('Hard RAM bank exceeds 32 local columns')
    # Two complete words leave the queue at its periodic boundary. Idle
    # input clocks can never increase occupancy compared with this stream.
    backlog=[0]*8;peak=[0]*8;deferred=0
    for pair in list(range(128))*2:
        groups=[d>>13 for d in columns[2*pair:2*pair+2]]
        for g in range(8):
            backlog[g]=max(0,backlog[g]+groups.count(g)-1)
            peak[g]=max(peak[g],backlog[g]);deferred+=backlog[g]
        if pair==127 and any(backlog): raise ValueError('Pending raw column across the word boundary')
    if max(peak)>1: raise ValueError('An input bank needs two deferred writes')
    steps=[max(map(len,grouped)) for grouped in scheduled]
    if not all(1<=n<=8 for n in steps): raise ValueError('Invalid prefetch burst')
    reads=[31<<5]*(8*32*8);seen=set()
    for r,grouped in enumerate(scheduled):
        for g,operations in enumerate(grouped):
            for step,(b,slot) in enumerate(operations):
                if (r,b) in seen: raise ValueError('Two columns feed one first-use operand')
                seen.add((r,b));reads[256*g+8*r+step]=b<<5|slot
    if len(seen)!=256: raise ValueError('First-pass schedule lost a column')
    physical=sum(g<<(3*b) for b,g in owner.items())
    last=sum((n-1)<<(3*r) for r,n in enumerate(steps))
    files={MAP:f"localparam [86:0] QC_PREFETCH_PHYSICAL=87'h{physical:x};\nlocalparam [86:0] QC_PREFETCH_LAST=87'h{last:x};\n",
           COLUMNS:''.join(f'{v:04x}\n' for v in columns), READS:''.join(f'{v:03x}\n' for v in reads)}
    for name,content in files.items():
        path=ROOT/name
        if emit: path.write_bytes(content.encode())
        elif path.read_bytes()!=content.encode(): raise ValueError('Frozen map differs: '+name)
    record=dict(source='Constructive assignment of all 256 natural columns to eight single-read/write raw RAMs, frozen QC graph',
                contexts=16,local_columns_per_ram=32,depth_per_ram=512,width_per_ram=1024,
                operand_groups=GROUPS,layer_read_clocks=steps,total_read_clocks=sum(steps),
                maximum_deferred_columns_by_ram=peak,deferred_bank_clocks_per_word=deferred//2,
                graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),rom_sha256={k:digest(ROOT/k) for k in files})
    if emit: write_plan(ROOT/PLAN,record)
    elif json.loads((ROOT/PLAN).read_bytes())!=json.loads(json.dumps(record)):
        raise ValueError('Physical first-use schedule differs from its receipt')
    return rows,first


def main(mode,ahead=False):
    rows,first=layout(mode=='plan')
    if mode=='plan': return
    files=[RTL,MAP,COLUMNS,READS,PLAN,'results/wp2-qc-base.txt','tools/wp2_qc_channel_prefetch.py','tools/wp2_qc_link_banks.py']
    tcl='vivado/qc_storage_cut.tcl' if mode=='synth' else 'vivado/wp2_unit.tcl'
    tb='sim/tb_qc_channel_prefetch.sv'
    name='wp2-qc-channel-prefetch-'+('ahead-' if ahead else '')+mode
    work=stage(name,files+([tb] if mode=='xsim' else [tcl,XDC]))
    if mode=='synth':
        logs=run_synthesis(work,tcl,['wide-prefetch-ahead' if ahead else 'wide-prefetch'])
        publish(name,work,files+[tcl,XDC],['native.txt','utilization.rpt','hierarchy.rpt','storage.dcp',*logs],
                dict(source='Vivado 2019.1 technology synthesis of all 16 raw contexts, eight RAMs, two rotators, input queues and all 29 operand registers',
                     metrics=utilization(work/'utilization.rpt'),application_port_measured=False))
        return
    if mode=='ooc':
        run_tool(DEFAULT_BIN,'vivado',['-mode','batch','-nolog','-nojournal','-source',tcl,'-tclargs','neon_qc_channel_prefetch',str(int(ahead))],work,'native.txt')
        timing=dict(s.split(' ',1) for s in (work/'internal-paths.txt').read_text().splitlines())
        publish(name,work,files+[tcl,XDC],['native.txt','unit.dcp','utilization.rpt','timing.rpt','route.rpt','drc.rpt','internal-paths.txt'],
                dict(source='Vivado 2019.1 SLR3 OOC of all 16 wide-channel contexts with local operand staging',
                     metrics=read_metrics(work),register_paths=timing,clock_ns=3.2,application_port_measured=False))
        return
    rng=random.Random(0x256c01)
    with (work/'input.hex').open('w',encoding='ascii',newline='\n') as inputs,(work/'expected.hex').open('w',encoding='ascii',newline='\n') as outputs:
        for _ in range(20):
            values=[rng.randrange(16) for _ in range(65536)]
            for k in range(0,len(values),512):
                inputs.write(''.join(format(v,'x') for v in reversed(values[k:k+512]))+'\n')
            for r,row in enumerate(rows):
                active=0;operands=[0]*29
                for c,shift in row:
                    edge=first[c]
                    if edge['consumer']!=r: continue
                    b=edge['bank'];active|=1<<b
                    operands[b]=sum(values[256*c+(z+shift)%256]<<(4*z) for z in range(256))
                outputs.write(f'{active:x} '+''.join(f'{v:0256x}' for v in reversed(operands))+'\n')
    run_tool(DEFAULT_BIN,'xvlog',['--sv',RTL,tb],work,'compile.txt')
    bench='tb_qc_channel_prefetch_ahead' if ahead else 'tb_qc_channel_prefetch'
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps',bench,'-s','prefetch'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['prefetch','-R'],work,'sim.txt')
    if 'NEON_PREFETCH_PASS words=20 checked_llrs=1310720' not in (work/'sim.txt').read_text(errors='replace'):
        raise ValueError((work/'sim.txt').read_text(errors='replace')[-1500:])
    publish(name,work,files+[tb],['compile.txt','elab.txt','sim.txt','input.hex','expected.hex'],
            dict(source='Native XSim, natural-column/lift scoreboard, simultaneous input, prefetch and delayed consumption',
                 words=20,contexts=16,checked_llrs=20*65536,mismatches=0,issue_on_final_read=ahead,application_port_measured=False))


if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('mode',choices=('plan','xsim','synth','ooc'))
    args.add_argument('--ahead',action='store_true')
    options=args.parse_args();main(options.mode,options.ahead)

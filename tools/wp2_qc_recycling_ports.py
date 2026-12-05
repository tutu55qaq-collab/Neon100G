"""Schedule fixed layer/word lanes and exercise two independent READ_FIRST posterior streams."""
import argparse
from collections import Counter
import json
import random

from common import DEFAULT_BIN,ROOT,digest,run_tool,stage,write_plan
from wp2_hardware import publish
from wp2_qc_link_banks import allocation


PERIOD=84
RTL='rtl/qc_recycling_ram.sv'
PLAN='results/wp2-qc-recycling-ports.json'


def issue_times(edges):
    # Every clock a layer handles three lifts, each belonging to three
    # independent words. Every 21st clock a shared lane handles a fourth.
    phase=[z//64*21+min(z%64//3,20) for z in range(256)]
    local=[3 if z%64==63 else z%64%3 for z in range(256)]
    starts=[];rotations=[];times=[];lanes=[]
    for r in range(29):
        past=[e for e in edges if e['consumer']==r and e['producer']<r]
        earliest=[max((times[e['producer']][(z+e['shift'])%256]+9 for e in past),default=0) for z in range(256)]
        def start_at(rotation):
            required=max(t-phase[(z-rotation)%256] for z,t in enumerate(earliest))
            return required+(r+1-required)%21,required,rotation
        start,_,rotation=min(start_at(i) for i in range(256))
        starts.append(start);rotations.append(rotation)
        times.append([start+phase[(z-rotation)%256] for z in range(256)])
        lanes.append([local[(z-rotation)%256] for z in range(256)])
    wrap=max(times[e['producer']][(z+e['shift'])%256]+9-times[e['consumer']][z]
             for e in edges if e['producer']>=e['consumer'] for z in range(256))
    visit=(wrap+PERIOD-1)//PERIOD*PERIOD
    resources=Counter()
    for r in range(29):
        for z in range(256):
            j=lanes[r][z]
            lane=3*r+j if j<3 else 87+r//21
            resources[times[r][z]%PERIOD,lane]+=1
    if len(resources)!=7424 or max(resources.values())!=1: raise ValueError('A physical lift lane is scheduled twice')
    return times,lanes,starts,rotations,visit


def recycle(lag):
    # A previous value is needed exactly once. Its address is reused on the
    # same edge that consumes it. Follow t -> t+lag(t mod 84). Each orbit
    # advances an integer number of batches, providing that many distinct
    # live slots. Address equality is preserved for every batch number.
    rows=[None]*PERIOD
    offset=0
    for origin in range(PERIOD):
        if rows[origin] is not None: continue
        path={};t=origin
        while t%PERIOD not in path:
            if rows[t%PERIOD] is not None: raise ValueError('Return is not a permutation')
            path[t%PERIOD]=t//PERIOD;t+=lag[t%PERIOD]
        n=t//PERIOD
        if n<=0 or t%PERIOD!=origin: raise ValueError('Invalid in-place lifetime')
        for phase,epoch in path.items(): rows[phase]=(offset,epoch,n)
        offset+=n
    if offset*PERIOD!=sum(lag): raise ValueError('Unaccounted live data')
    for p,dt in enumerate(lag):
        q=(p+dt)%PERIOD
        base,epoch,n=rows[p];base_q,epoch_q,n_q=rows[q]
        if base!=base_q or n!=n_q or ((p+dt)//PERIOD-epoch_q+epoch)%n:
            raise ValueError('The old contents would be overwritten at a different address')
    return offset,rows


def fixed_write(pairs):
    # Write at the same phase distance from the target read every visit.
    # Try zero and one input register. The earliest true producer on the
    # preceding visit and the consumer deadline both constrain the shift.
    for allowed in (0,1):
        w0,r0,_,_=pairs[0]
        for delay in range(allowed+1):
            distance=(r0-w0-delay)%PERIOD
            waits=[(r-w-distance)%PERIOD for w,r,_,_ in pairs]
            if max(waits)<=allowed and all(w+d<r for (w,r,_,_),d in zip(pairs,waits)):
                return waits
    raise ValueError('Cannot present one write and one read per physical port per clock')


def plan():
    _,edges=allocation()
    times,lanes,starts,rotations,visit=issue_times(edges)
    fields=[];spill_reads=Counter();spill_writes=Counter();sources=Counter()
    layout={}
    for e in edges:
        p,r,shift=e['producer'],e['consumer'],e['shift']
        for j in range(4):
            pairs=[(times[p][(z+shift)%256]+8,times[r][z]+(visit if r<=p else 0),lanes[p][(z+shift)%256],z)
                   for z in range(256) if lanes[r][z]==j]
            if any(w>=t for w,t,_,_ in pairs): raise ValueError('Unretired posterior read')
            if j==3:
                for w,t,_,_ in pairs: spill_writes[w%PERIOD]+=1;spill_reads[t%PERIOD]+=1
                continue
            waits=fixed_write(pairs)
            lag=[None]*PERIOD
            for (w,t,_,_),d in zip(pairs,waits):
                k=(w+d)%PERIOD
                if lag[k] is not None: raise ValueError('Write conflict')
                lag[k]=t-w-d
            if set((k+d)%PERIOD for k,d in enumerate(lag))!=set(range(PERIOD)): raise ValueError('Read conflict')
            depth,addresses=recycle(lag)
            identity=(e['column'],r,j)
            fields.append((depth,tuple(lag),identity))
            layout[identity]=addresses
            sources[max(waits),len({(role,d) for (_,_,role,_),d in zip(pairs,waits)})]+=1
    by_profile=Counter(profile for _,profile,_ in fields)
    # Four 18-bit streams fit an UltraRAM port when both addresses can be
    # shared. Do not count an independently addressed stream as a free bit.
    exact_quads=sum(n//4 for n in by_profile.values())
    if sum(spill_reads.values())+len(fields)*PERIOD!=212480: raise ValueError('QC edge census mismatch')
    shallow=sorted((depth,i) for depth,_,i in fields if depth<=1000)
    first=max((v for v in shallow if v[0]<=511),key=lambda v:v[0])
    second=max((v for v in shallow if v[0]+first[0]<=1024 and v[1]!=first[1]),key=lambda v:v[0])
    selected=[first,second]
    sample=[dict(field=list(i),depth=d,address_rows=layout[i],lag=next(p for _,p,x in fields if x==i)) for d,i in selected]
    record=dict(source='Exact cyclic ordering and address proofs on the frozen 29-layer graph',
                graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),word_lanes=3,lift_engines=89,physical_checks=267,
                batch_visit_clocks=84,word_batch_slots=visit//PERIOD,pass_revisit_clocks=visit,layer_starts=starts,layer_rotations=rotations,
                fixed_18bit_streams=len(fields),fixed_scalar_edges_per_visit=len(fields)*PERIOD*3,
                shared_scalar_edges_per_visit=sum(spill_reads.values())*3,
                fixed_source_choices={f'{d} clock, {choices} sources':n for (d,choices),n in sorted(sources.items())},
                minimum_and_maximum_direct_depth=[min(x[0] for x in fields),max(x[0] for x in fields)],
                fixed_streams_deeper_than_1k=sum(d>1024 for d,_,_ in fields),distinct_return_profiles=len(by_profile),
                exact_72bit_quadruples=exact_quads,shared_write_peak=max(spill_writes.values()),shared_read_peak=max(spill_reads.values()),
                selected_dual_port_fields=sample,storage_quota_proven=False,
                excludes='physical allocation of other fields, the exceptional fourth lift, check-state RAM, channel and full receiver')
    write_plan(ROOT/PLAN,record)
    return sample


def address(field,t):
    base,epoch,period=field['address_rows'][t%PERIOD]
    return base+(t//PERIOD-epoch)%period


def main(mode):
    fields=plan()
    if mode=='plan': return
    name='wp2-qc-recycling-ports-xsim'
    tb='sim/tb_qc_recycling_ram.sv'
    files=[RTL,tb,PLAN,'tools/wp2_qc_recycling_ports.py','results/wp2-qc-base.txt','tools/wp2_qc_link_banks.py']
    work=stage(name,files)
    rng=random.Random(0x18184);due=[{},{}];checked=0
    with (work/'transfers.hex').open('w',encoding='ascii',newline='\n') as f:
        for tick in range(4096):
            row=[]
            for lane,field in enumerate(fields):
                slot=address(field,tick)+(fields[0]['depth'] if lane else 0)
                value=rng.randrange(1<<18);future=tick+field['lag'][tick%PERIOD]
                if future in due[lane]: raise ValueError('Two consumers at one tick')
                due[lane][future]=value
                valid=tick in due[lane];expected=due[lane].pop(tick,0);checked+=int(valid)
                row.extend([slot,value,int(valid),expected])
            if row[0]==row[4]: raise ValueError('Both write ports address the same word')
            f.write(' '.join(f'{v:x}' for v in row)+'\n')
    glbl=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
    run_tool(DEFAULT_BIN,'xvlog',['--sv',RTL,tb,str(glbl)],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps','tb_qc_recycling_ram','glbl','-s','ports'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['ports','-R'],work,'sim.txt')
    if f'NEON_RECYCLE_PASS clocks=4096 reads={checked}' not in (work/'sim.txt').read_text(errors='replace'):
        raise ValueError((work/'sim.txt').read_text(errors='replace')[-1200:])
    publish(name,work,files,['transfers.hex','compile.txt','elab.txt','sim.txt'],
            dict(source='Native XSim of one RAMB18E2 in true dual-port READ_FIRST mode, two actual frozen graph paths',
                 checked_bits=18*checked,clocks=4096,logical_addresses=sum(f['depth'] for f in fields),
                 written_18bit_words=8192,mismatches=0,application_port_measured=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('mode',choices=('plan','xsim'))
    main(parser.parse_args().mode)

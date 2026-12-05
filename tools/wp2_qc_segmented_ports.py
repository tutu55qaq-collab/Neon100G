"""Pack the frozen 64/64/64/64/16 layer schedule into single-read/write hard ports."""
from collections import Counter,defaultdict
from hashlib import sha256
from heapq import heapify,heappop,heappush
import argparse
import json
import random
from common import DEFAULT_BIN,ROOT,digest,run_synthesis,run_tool,stage
from wp2_qc_link_banks import allocation


PERIOD=28
VISIT=13*PERIOD


def demands():
    rows,links=allocation()
    transfers=Counter()
    def issue(layer,lift):
        groups=4 if layer<28 else 16
        return 12*layer+lift%groups
    def add(write,read,bits):
        if read<=write: raise ValueError('Read before the synchronous write retires')
        transfers[write%PERIOD,read%PERIOD,read//PERIOD-write//PERIOD]+=bits
    for edge in links:
        p,r=edge['producer'],edge['consumer']
        for z in range(256):
            add(issue(p,(z+edge['shift'])%256)+8,issue(r,z)+(VISIT if r<=p else 0),6)
    for r in range(29):
        for z in range(256): add(issue(r,z)+8,issue(r,z)+VISIT,38)
    if sum(transfers.values())!=830*256*6+29*256*38: raise ValueError('Incomplete graph traffic')
    return transfers


def phase_options(key,slack):
    w,r,age=key
    for later in range(slack+1):
        for earlier in range(slack+1):
            write=w+later;read=r+age*PERIOD-earlier
            if read>write:
                yield (write%PERIOD,read%PERIOD,read//PERIOD-write//PERIOD),(later,earlier)


def pack(traffic,slack):
    options={k:dict(phase_options(k,slack)) for k in traffic}
    remaining={k:v%72 for k,v in traffic.items()}
    targets=defaultdict(list)
    for source,value in remaining.items():
        if value:
            for dest in options[source]: targets[dest].append(source)
    counts={d:sum(remaining[s] for s in sources) for d,sources in targets.items()}
    heap=[(-n,d) for d,n in counts.items()];heapify(heap)
    packets=[];wr=[0]*PERIOD;rd=[0]*PERIOD
    def insert(target,pieces):
        size=sum(n for _,n in pieces);demand=1 if size<=36 else 2
        wr[target[0]]+=demand;rd[target[1]]+=demand
        packets.append((target,pieces,size))
    # First match the otherwise wasted tails. An edge bit retains its
    # producer and consumer times and can spend at most slack clocks in
    # registers at each end of the synchronous RAM.
    while heap:
        negative,dest=heappop(heap)
        if -negative!=counts[dest] or not counts[dest]: continue
        space=min(72,counts[dest]);pieces=[]
        for source in sorted(targets[dest],key=lambda s:(len(options[s]),-remaining[s],s)):
            amount=min(remaining[source],space)
            if not amount: continue
            pieces.append((source,amount));remaining[source]-=amount;space-=amount
            for other in options[source]:
                counts[other]-=amount
                if counts[other]: heappush(heap,(-counts[other],other))
            if not space: break
        insert(dest,pieces)
    units=[s for s,n in traffic.items() for _ in range(n//72)]
    random.Random(27564).shuffle(units)
    for source in units:
        dest=min(options[source],key=lambda d:(max(wr[d[0]],rd[d[1]]),wr[d[0]]+rd[d[1]],sum(options[source][d]),d))
        insert(dest,[(source,72)])
    restored=Counter();flight=[0]*PERIOD
    for (w,r,age),pieces,total in packets:
        if not 0<=age<16 or not 0<total<=72: raise ValueError('Port lifetime or width exceeded')
        for source,n in pieces:
            restored[source]+=n
            late,early=options[source][w,r,age]
            for tick in range(late): flight[(source[0]+tick)%PERIOD]+=n
            for tick in range(early): flight[(r+tick)%PERIOD]+=n
    if restored!=traffic: raise ValueError('Lost or repeated graph bits')
    return packets,wr,rd,flight


def ultra_selection(packets):
    # Route a regular 264-port factor of full-width packets onto URAM.
    # Remaining wide packets take two independently addressed RAMB18s.
    limit=264;n=2*PERIOD+2;s=n-2;t=n-1
    residual=[[0]*n for _ in range(n)]
    pairs=defaultdict(list)
    for i,((w,r,_),_,bits) in enumerate(packets):
        if bits>36: pairs[w,r].append(i)
    for (w,r),items in pairs.items(): residual[w][PERIOD+r]=len(items)
    for phase in range(PERIOD): residual[s][phase]=limit;residual[PERIOD+phase][t]=limit
    while sum(residual[s]):
        parent={s:s};queue=[s]
        for a in queue:
            if t in parent: break
            for b,c in enumerate(residual[a]):
                if c and b not in parent: parent[b]=a;queue.append(b)
        if t not in parent: raise ValueError('Full-width URAM factor is infeasible')
        path=[];b=t
        while b!=s: a=parent[b];path.append((a,b));b=a
        flow=min(residual[a][b] for a,b in path)
        for a,b in path: residual[a][b]-=flow;residual[b][a]+=flow
    return {i for (w,r),items in pairs.items() for i in items[:len(items)-residual[w][PERIOD+r]]}


def banks(edges):
    # A bank may write and read one packet in each clock phase. A perfect
    # matching on write/read phases is one real single-read/write RAM.
    items=defaultdict(list);size=PERIOD
    for w,r,token in edges: items[w,r].append(token)
    count=[[len(items[w,r]) for r in range(size)] for w in range(size)]
    wd=[sum(row) for row in count];rd=[sum(row[r] for row in count) for r in range(size)]
    degree=max(wd+rd)
    for w in range(size):
        for r in range(size):
            add=min(degree-wd[w],degree-rd[r]);count[w][r]+=add;wd[w]+=add;rd[r]+=add
    assigned={}
    for bank in range(degree):
        match={}
        def augment(w,seen):
            for r,n in enumerate(count[w]):
                if not n or r in seen: continue
                seen.add(r)
                if r not in match or augment(match[r],seen): match[r]=w;return True
            return False
        if not all(augment(w,set()) for w in range(size)): raise ValueError('Missing perfect matching')
        for r,w in match.items():
            count[w][r]-=1
            if items[w,r]: assigned[items[w,r].pop()]=bank
    if len(assigned)!=len(edges): raise ValueError('Port allocation is incomplete')
    return degree,assigned


def native(mode,packets,umap,bmap,nu,nb):
    from wp2_qc_batch_impl import utilization
    from wp2_hardware import XDC,publish
    rtl='rtl/qc_phase_fabric.sv';tb='sim/tb_qc_phase_fabric.sv';tcl='vivado/qc_storage_cut.tcl'
    name='wp2-qc-segmented-ports-'+mode
    files=[rtl,'results/wp2-qc-base.txt','results/wp2-qc-segmented-ports.json','tools/wp2_qc_segmented_ports.py']
    files+=([XDC,tcl] if mode=='synth' else [tb]);work=stage(name,files)
    geometry='rtl/qc_phase_config.svh';rom='rtl/phase_transport.mem'
    width=nu*72+nb*36;n=nu+nb
    (work/geometry).write_bytes((f'`define QC_PHASE_WIDTH {width}\n`define QC_PHASE_ULTRAS {nu}\n`define QC_PHASE_PORTS {n}\n').encode())
    table=[[0]*32 for _ in range(n)]
    for mapping,offset in ((umap,0),(bmap,nu)):
        for (i,_),local in mapping.items():
            w,r,age=packets[i][0];port=table[local+offset]
            if port[w]&1024 or port[r]&512: raise ValueError('Simultaneous accesses in a physical port')
            port[w]|=1024;port[r]|=512+(w<<4)+age
    (work/rom).write_bytes(''.join(f'{v:03x}\n' for port in table for v in port).encode())
    if mode=='synth':
        retries=run_synthesis(work,tcl,['phase-fabric'])
        publish(name,work,files,[geometry,rom,'native.txt','hierarchy.rpt','utilization.rpt','storage.dcp',*retries],
                dict(source='Vivado 2019.1 technology mapping of every scheduled state port and real address decoder',
                     metrics=utilization(work/'utilization.rpt'),scheduled_uram=nu,scheduled_ramb18=nb,
                     excludes='endpoint retiming, data-selection logic, QC arithmetic, ingress and delivery'))
        return
    widths=[72]*nu+[36]*nb;checked=0
    # Independent data on every physical port and clock, followed across
    # two visit-counter wraps. The response oracle uses issue times instead
    # of a copied RAM model, including simultaneous reads and writes.
    rng=random.Random(0x16a264)
    history=[];which_read=[[] for _ in range(PERIOD)]
    for i,port in enumerate(table):
        for phase,d in enumerate(port[:PERIOD]):
            if d&512: which_read[phase].append((i,(d>>4)&31,d&15))
    lengths=[w//4 for w in widths]
    def emit(stream,values):
        stream.write(''.join(format(v,f'0{digits}x') for v,digits in zip(reversed(values),reversed(lengths)))+'\n')
    with (work/'write.hex').open('w',encoding='ascii') as wr,(work/'read.hex').open('w',encoding='ascii') as rd,(work/'mask.hex').open('w',encoding='ascii') as mask:
        for tick in range(36*PERIOD):
            visit,phase=divmod(tick,PERIOD)
            value=[rng.getrandbits(w) for w in widths];emit(wr,value);history.append(value)
            output=[0]*n;enabled=[0]*n
            for i,wp,age in which_read[phase]:
                written=(visit-age)*PERIOD+wp
                if written<0: continue
                if written>=tick or not table[i][wp]&1024: raise ValueError('No earlier producer for scheduled read')
                output[i]=history[written][i];enabled[i]=(1<<widths[i])-1;checked+=widths[i]
            emit(rd,output);emit(mask,enabled)
    run_tool(DEFAULT_BIN,'xvlog',['--sv',rtl,tb],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc_phase_fabric','-s','ports'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['ports','-R'],work,'sim.txt')
    if f'NEON_PHASE_PORTS_PASS clocks=1008 ports={n}' not in (work/'sim.txt').read_text(errors='replace'): raise ValueError('Physical RAM port mismatch')
    publish(name,work,files,[geometry,rom,'compile.txt','elab.txt','sim.txt','write.hex','read.hex','mask.hex'],
            dict(source='Native XSim of every scheduled RAM port with independent bank data, 36 visit epochs',
                 physical_ports=n,cycles=1008,compared_physical_read_bits=checked,mismatches=0,
                 excludes='QC arithmetic and the endpoint data-selection network'))


def main(mode):
    traffic=demands();summary=[];selected=None
    for slack in (0,1,2,3):
        packets,writes,reads,flight=pack(traffic,slack)
        ultra=ultra_selection(packets);u_ports=[];b_ports=[]
        for i,((w,r,_),_,bits) in enumerate(packets):
            if i in ultra: u_ports.append((w,r,(i,0)))
            else:
                b_ports.append((w,r,(i,0)))
                if bits>36: b_ports.append((w,r,(i,1)))
        nu,umap=banks(u_ports);nb,bmap=banks(b_ports)
        # Actual read addresses use (visit-age) mod 16, writes use visit
        # mod 16. The write phase selects a disjoint 16-address page.
        for i,((w,r,age),pieces,bits) in enumerate(packets):
            if r+age*PERIOD<=w or r+age*PERIOD>=w+16*PERIOD: raise ValueError('RAM address reuse hazard')
            if (i,0) not in (umap if i in ultra else bmap): raise ValueError('Unallocated packet')
        layout=sha256()
        for i,packet in enumerate(packets):
            locations=[umap.get((i,0),-1),bmap.get((i,0),-1),bmap.get((i,1),-1)]
            layout.update(repr((packet,locations)).encode('ascii'))
        row=dict(maximum_write_delay_and_read_advance_clocks=slack,uram=nu,ramb18=nb,bram36_tiles=(nb+1)//2,
                 ram_depth=16*PERIOD,peak_endpoint_bits_in_flight=max(flight),phase_write_half_ports=writes,
                 phase_read_half_ports=reads,transport_sha256=layout.hexdigest(),
                 fits_state_ports=nu<=264 and nb<=1048)
        summary.append(row);print(slack,nu,nb,row['bram36_tiles'],max(flight),flush=True)
        if row['fits_state_ports']: selected=slack;break
    record=dict(source='Constructive periodic hard-port allocation on the frozen QC graph; no RTL synthesis',
                graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),code_sha256=digest(ROOT/'tools/wp2_qc_segmented_ports.py'),
                layer_widths=[64,64,64,64,16],layers_per_engine=[7,7,7,7,1],clocks_per_visit=PERIOD,
                bits_each_visit=sum(traffic.values()),posterior_edge_values=830*256,check_states=29*256,
                posterior_bits_per_value=6,check_bits_per_state=38,contexts=13,selected_slack=selected,cases=summary,
                includes='posterior values and old/new check messages, independent read/write ports and address lifetimes',
                excludes='channel ingress, final signs, early-stop control, arithmetic, transport muxes, placement and application throughput')
    (ROOT/'results/wp2-qc-segmented-ports.json').write_bytes((json.dumps(record,indent=2)+'\n').encode())
    if mode!='plan':
        if selected is None: raise ValueError('No RAM allocation within the state port budget')
        native(mode,packets,umap,bmap,nu,nb)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('plan','xsim','synth'),default='plan',nargs='?')
    main(parser.parse_args().mode)

"""Reuse physical QC posterior wires across clock phases without changing RAM timing or arithmetic."""
from array import array
from collections import Counter, defaultdict
from hashlib import sha256
import argparse
import random

from common import ROOT, digest, write_plan
from wp2_qc_fixed_state import plan
from wp2_qc_link_banks import allocation
from wp2_qc_phase_endpoints import CHECK_BITS, CHECKS, degrees, issue, native
from wp2_qc_segmented_ports import PERIOD, VISIT, phase_options


def posterior_classes(packets, umap, bmap, nu):
    edges=defaultdict(list)
    slots=defaultdict(list)
    for e in allocation()[1]:
        p, r = e['producer'], e['consumer']
        for z in range(256):
            wt, src = issue(p,(z+e['shift'])%256)
            rt, dst = issue(r,z)
            wt+=8
            if r<=p: rt+=VISIT
            key=wt%PERIOD,rt%PERIOD,rt//PERIOD-wt//PERIOD
            edges[key].append((src*29+e['write_edge'],dst*29+e['read_edge']))
    # Operate on whole six-bit posterior values. A 72-bit RAM holds 12,
    # and a RAMB18 holds six. The same bit significance is wired at both ends.
    for i,(target,pieces,bits) in enumerate(packets):
        pos=0
        for key,length in pieces:
            if length%6: raise ValueError('Fragment of a posterior in the schedule')
            late,early=dict(phase_options(key,1))[target]
            for _ in range(length//6):
                if (i,0) in umap: pin=umap[i,0]*12+pos
                else: pin=nu*12+6*bmap[i,pos//6]+pos%6
                slots[key].append((pin,late,early))
                pos+=1
        if pos*6!=bits: raise ValueError('Incomplete scheduled RAM word')
    if set(slots)!=set(edges) or any(len(edges[k])!=len(s) for k,s in slots.items()):
        raise ValueError('Logical and physical posterior counts disagree')
    return edges,slots


def assign(edges,slots,physical,rounds):
    writes=[Counter() for _ in range(physical)]
    reads=[Counter() for _ in range(physical)]
    def account(key,order,delta):
        for (bus,late,early), index in zip(slots[key],order):
            src,dst=edges[key][index]
            for counts,pin in ((writes[bus],2*src+late),(reads[bus],2*dst+early)):
                counts[pin]+=delta
                if not counts[pin]: del counts[pin]
    def cost(): return sum(map(len,writes))+sum(map(len,reads))
    assignment={k:list(range(len(raw))) for k,raw in edges.items()}
    for k,order in assignment.items(): account(k,order,1)
    costs=[cost()]
    for sweep in range(rounds):
        keys=sorted(edges)
        random.Random(52708+sweep).shuffle(keys)
        for key in keys:
            raw,places,old=edges[key],slots[key],assignment[key]
            index_w={s:i for i,(s,d) in enumerate(raw)}
            index_r={d:i for i,(s,d) in enumerate(raw)}
            if len(index_w)!=len(raw) or len(index_r)!=len(raw): raise ValueError('Active compute pin used twice')
            account(key,old,-1)
            def added_cost(order):
                return sum((2*raw[i][0]+l not in writes[b])+(2*raw[i][1]+e not in reads[b])
                           for (b,l,e),i in zip(places,order))
            old_cost=added_cost(old)
            candidates=[]
            for bus,late,early in places:
                ws={index_w[v//2] for v in writes[bus] if v%2==late and v//2 in index_w}
                rs={index_r[v//2] for v in reads[bus] if v%2==early and v//2 in index_r}
                candidates.append((ws&rs,ws|rs))
            result=[-1]*len(raw);used=set()
            for priority in (0,1):
                # Scarce choices first. Prefer values with both wires already
                # present. Unmatched slots still get exactly one real edge.
                free=sorted((j for j,n in enumerate(result) if n<0),key=lambda j:len(candidates[j][priority]))
                for j in free:
                    available=candidates[j][priority]-used
                    if available:
                        i=min(available,key=lambda n:(abs((raw[n][0]%29)*physical//29-places[j][0]),n))
                        result[j]=i;used.add(i)
            remaining=sorted(set(range(len(raw)))-used,key=lambda i:(raw[i][0]%29,raw[i][0],raw[i][1]))
            unfilled=sorted((j for j,n in enumerate(result) if n<0),key=lambda j:places[j][0])
            for j,i in zip(unfilled,remaining): result[j]=i
            if added_cost(result)>old_cost: result=old
            if len(set(result))!=len(raw): raise ValueError('Lost or duplicate posterior')
            assignment[key]=result;account(key,result,1)
        costs.append(cost())
        if costs[-1]>costs[-2]: raise ValueError('Endpoint optimization raised the number of active wires')
        if costs[-1]==costs[-2]: break
    return assignment,costs


def main(mode,rounds):
    packets,umap,bmap,pu,nb=plan()
    edges,slots=posterior_classes(packets,umap,bmap,pu)
    assignments,costs=assign(edges,slots,pu*12+nb*6,rounds)
    nu=144+pu
    write=[array('i',[-1])*(nu*72+nb*36) for _ in range(PERIOD)]
    read=[array('i',[-1])*(CHECK_BITS*CHECKS) for _ in range(PERIOD)]
    identity=sha256()
    for phase in range(PERIOD):
        for lane in range(CHECKS):
            for j in range(38):
                pin=lane*CHECK_BITS+174+j;bus=lane*38+j
                write[phase][bus]=2*pin;read[phase][pin]=2*bus
    for key,order in assignments.items():
        for (bus,late,early),i in zip(slots[key],order):
            src,dst=edges[key][i]
            source=CHECK_BITS*(src//29)+6*(src%29)
            sink=CHECK_BITS*(dst//29)+6*(dst%29)
            offset=144*72+6*bus
            pw=(key[0]+late)%PERIOD
            for b in range(6):
                if write[pw][offset+b]>=0 or read[key[1]][sink+b]>=0: raise ValueError('Conflict in actual physical port')
                write[pw][offset+b]=2*(source+b)+late
                read[key[1]][sink+b]=2*(offset+b)+early
    for matrix in (write,read):
        for row in matrix: identity.update(row.tobytes())
    prefix='wp2-qc-phase-endpoints-local-'+str(rounds)
    record=dict(source='Physical six-bit posterior assignment within fixed producer/consumer phase and lifetime classes',
                bits_each_visit=1556992,posterior_values_each_visit=sum(map(len,edges.values())),sweeps=rounds,
                posterior_scalar_wire_counts_by_sweep=costs,local_check_pins=CHECKS*38,uram=nu,ramb18=nb,
                distinct_sources_per_write_bit=degrees(write),distinct_ram_sources_per_consumer_bit=degrees(read),
                pin_map_sha256=identity.hexdigest(),graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),
                generator_sha256=digest(ROOT/'tools/wp2_qc_local_endpoints.py'))
    write_plan(ROOT/'results'/(prefix+'.json'),record,sort_keys=True)
    print('Distinct posterior wires across phases',costs,flush=True)
    if mode!='plan':
        native(mode,write,read,nu,nb,record,prefix,('tools/wp2_qc_local_endpoints.py','tools/wp2_qc_fixed_state.py',
              'results/wp2-qc-fixed-state-plan.json'),dedicated=144)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('plan','xsim','synth'))
    parser.add_argument('--sweeps',type=int,choices=(0,4),default=4)
    args=parser.parse_args();main(args.mode,args.sweeps)

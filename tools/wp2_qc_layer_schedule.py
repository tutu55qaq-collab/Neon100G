"""Find an earlier layer schedule and independently validate every current/wrap dependency."""
from argparse import ArgumentParser
from collections import Counter
import json
import subprocess

from common import ROOT,digest,write_plan
from wp2_compare import build
from wp2_qc_link_banks import allocation


def main(count,natural):
    driver='tools/wp2_qc_layer_schedule.cpp'
    _,work,env,exe=build([driver],driver=driver)
    rows,_=allocation()
    (work/'incidence.txt').write_bytes(('\n'.join(str(len(r))+' '+' '.join(f'{c} {s}' for c,s in r) for r in rows)+'\n').encode())
    command=[str(exe),str(count)]+(['natural'] if natural else [])
    record=json.loads(subprocess.check_output(command,env=env,cwd=work))
    order=record['rows'];m=record['lift_multiplier']
    if sorted(order)!=list(range(29)) or (natural and order!=list(range(29))): raise ValueError('Invalid check permutation')
    occurrences=[[] for _ in range(256)]
    usage=set();helpers=Counter();span=0
    for j,row in enumerate(order):
        start,rot=record['starts'][j],record['rotations'][j]
        r=(start+20)%21;helper=87+helpers[r];helpers[r]+=1
        if helper>88: raise ValueError('Oversubscribed helper check')
        times=[]
        for z in range(256):
            i=(m*z-rot)&255;l=i%64;t=start+21*(i//64)+min(20,l//3)
            lane=helper if l==63 else 3*j+l%3
            if (t%84,lane) in usage: raise ValueError('Overlapping physical operators')
            usage.add((t%84,lane));times.append(t);span=max(span,t+8)
        for c,s in rows[row]:
            occurrences[c].append([times[(v-s)&255] for v in range(256)])
    wrap=0;edges=0
    for group in occurrences:
        for n,reading in enumerate(group):
            prev=group[n-1]
            pending=max(w+9-r for w,r in zip(prev,reading));edges+=256
            if n==0: wrap=max(wrap,pending)
            elif pending>0: raise ValueError('Read before the scalar posterior is available')
    if len(usage)!=7424 or edges!=212480 or span!=record['last_write'] or wrap!=record['minimum_wrap']:
        raise ValueError('Independent enumeration disagrees with the proposed schedule')
    record.update(source='Software schedule search and independent enumeration against the original frozen parity matrix',
        checked_edges_per_word=edges,checked_lifted_checks=len(usage),trials=count,arrival_period_clocks=84,
        original_receiver_layer_order=natural or order==list(range(29)),clock_cycles_left_before_1176=1176-span,
        matrix_sha256=digest(ROOT/'results/wp2-qc-base.txt'),search_sha256=digest(ROOT/driver),
        excludes='AWGN qualification of a changed row order, physical packing, throughput and routed timing')
    name='wp2-qc-recycling-layer-'+('natural' if natural else 'permuted')+'-search'
    write_plan(ROOT/'results'/(name+'.json'),record)
    print(json.dumps(record,indent=2))


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__);cli.add_argument('--count',type=int,default=4096);cli.add_argument('--natural',action='store_true')
    args=cli.parse_args();main(args.count,args.natural)

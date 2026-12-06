"""Run received AWGN words through the 267-check cyclic physical memory schedule."""
from array import array
from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path
import shutil
import subprocess
import sys

from common import ROOT, digest, write_plan
from wp2_compare import build
from wp2_qc_full import get_vectors
from wp2_qc_link_banks import allocation
from wp2_qc_recycling_fabric import START, ROTATION, PERIOD, PLAN, cyclic_graph,exceptional_layout, graph_paths, main as allocate
from wp2_qc_recycling_ports import fixed_write, recycle
import wp2_qc_recycling_paired as paired_fabric


def physical_layout(paired,epochs=None,pinned=False,pair_slack=8):
    if pinned and not epochs: raise ValueError('Pinned reads require a measured receive-layer schedule')
    if pair_slack!=8 and (not epochs or not 0<=pair_slack<84):
        raise ValueError('Port retiming must fit the selected 84-clock schedule')
    if epochs:
        delay='' if pair_slack==8 else f'-delay{pair_slack}'
        name=f'wp2-qc-recycling-layer{epochs}'+delay+('-pinned' if pinned else '')+'-fabric';plan='results/'+name+'.json'
        schedule=paired_fabric.permuted_schedule(epochs)
        if not (ROOT/plan).is_file() or not (ROOT/'build'/name/'layout.json').is_file() or json.loads((ROOT/plan).read_bytes())['schedule']!=schedule:
            paired_fabric.main(schedule,name,pair_slack,pinned=pinned)
    elif paired:
        paired_fabric.main()
        name,plan=paired_fabric.NAME,paired_fabric.PLAN
    else:
        allocate()
        name,plan='wp2-qc-recycling-fabric',PLAN
    path=ROOT/'build'/name/'layout.json'
    if digest(path)!=json.loads((ROOT/plan).read_bytes())['layout_sha256']:
        raise ValueError('Stale physical allocation')
    return path,plan


def write_geometry(work,layout):
    schedule=layout.get('schedule',dict(starts=START,rotations=ROTATION,lift_multiplier=35))
    fields,spill=graph_paths(**schedule)
    def location(row,z):
        v=(schedule['lift_multiplier']*z-schedule['rotations'][row])%256
        return schedule['starts'][row]+21*(v//64)+min(20,v%64//3), (3 if v%64==63 else v%64%3)
    extra,spill_assignment=exceptional_layout(spill,schedule,layout.get('pinned_helper_reads',False))
    if [list(row) for row in spill_assignment]!=layout['exceptional']: raise ValueError('Changed physical helper connections')
    field_id={tuple(f['id']):i for i,f in enumerate(fields)}
    profiles=[f['lag'] for f in fields]+extra
    shared_banks=layout['ultra']+layout.get('paired',[])
    retime={i:(late,early) for u in shared_banks for i,late,early in u['fields']}
    rows,edges=cyclic_graph(schedule.get('layer_order'))
    # Each logical pin gets its natural variable, physical read port and
    # read advance, physical write port and write delay, first/last-use bits.
    pins=array('i',[-1])*(7424*29*7)
    helper=defaultdict(int)
    clocks=array('i')
    for r in range(29):
        residue=(schedule['starts'][r]+20)%21
        shared=87+helper[residue];helper[residue]+=1
        for z in range(256):
            t,role=location(r,z)
            clocks.extend((t,3*r+role if role<3 else shared))
    index=0
    for edge in edges:
        p,r,delta=edge['producer'],edge['consumer'],edge['shift']
        roles=[[] for _ in range(4)]
        for z in range(256):
            prev=(z+delta)%256
            w,src_role=location(p,prev);t,role=location(r,z)
            roles[role].append((w+8,t+(schedule.get('visit_clocks',1176) if r<=p else 0),src_role,z))
        for role,pairs in enumerate(roles):
            if role<3:
                i=field_id[edge['column'],r,role]
                wl,re=retime.get(i,(0,0))
                physical=[(i,wait+wl,re) for wait in fixed_write(pairs)]
            else:
                physical=[]
                for w,t,_,_ in pairs:
                    wp,rp,bank=spill_assignment[index];index+=1
                    physical.append((len(fields)+bank,(wp-w)%PERIOD,(t-rp)%PERIOD))
            for (_,_,_,z),(port,late,early) in zip(pairs,physical):
                source=(p*256+(z+delta)%256)*29+edge['write_edge']
                dest=(r*256+z)*29+edge['read_edge']
                var=256*edge['column']+(z+rows[r][edge['read_edge']][1])%256
                if pins[7*dest+1]!=-1 or pins[7*source+3]!=-1: raise ValueError('Duplicate scheduled pin')
                pins[7*dest]=var; pins[7*dest+1]=port; pins[7*dest+2]=early; pins[7*dest+5]=int(r<=p)
                pins[7*source+3]=port; pins[7*source+4]=late; pins[7*source+6]=int(r<=p)
    if index!=len(spill) or sum(p>=0 for p in pins[1::7])!=212480: raise ValueError('Missing checks in clocked topology')
    # All address ranges of each BRAM refer to one underlying physical store.
    # Four UltraRAM fields access separate bit slices at the same address.
    port_rows=[None]*len(profiles);cells=0
    for bank in layout['blocks']:
        for i,base,depth in bank['ports']:
            actual,rowspec=recycle(profiles[i])
            if actual!=depth: raise ValueError('Incorrect physical depth')
            port_rows[i]=[0]+[v for b,e,n in rowspec for v in (cells+base+b,e,n)]
        cells+=2048 if bank['primitive']=='RAMB36E2' else 1024
    for number,u in enumerate(shared_banks):
        is_ultra=number<len(layout['ultra'])
        mask=int(u['high_phases'],16)
        read_lag=[None]*PERIOD
        for p in range(PERIOD):
            age=u['low']+PERIOD*((mask>>p)&1)
            read_lag[(p+age)%PERIOD]=age
        for j,(i,_,_) in enumerate(u['fields']):
            port_rows[i]=[1 if is_ultra else 2]+[v for age in read_lag for v in (cells+j,age,0)]
        cells+=2048*4 if is_ultra else 512*2
    with (work/'geometry.bin').open('wb') as f:
        array('i',[cells,len(port_rows)]).tofile(f)
        for spec in port_rows: array('i',spec).tofile(f)
        clocks.tofile(f);pins.tofile(f)


def received_fixture(epochs=None):
    if epochs:
        name='wp2-qc-recycling-layer-awgn-165-witness-vectors'
        return ROOT/'build'/name,json.loads((ROOT/'results'/(name+'.json')).read_bytes())['fixture_sha256']
    baseline=json.loads((ROOT/'results/wp2-qc-fixed-compute-xsim.json').read_bytes())['receiver_fixture_sha256']
    folder=ROOT/'build/wp2-qc-strict7-sixbit-vectors'
    if not all((folder/k).is_file() and digest(folder/k)==h for k,h in baseline.items()): folder=get_vectors(True,True,True)
    return folder,baseline


def main(paired=False,epochs=None,pinned=False):
    if sys.byteorder!='little' or array('i').itemsize!=4: raise ValueError('Requires little-endian 32-bit integer fixture')
    layout_file,plan=physical_layout(paired,epochs,pinned)
    name='wp2-qc-recycling-'+(f'layer{epochs}-' if epochs else 'paired-' if paired else '')+('pinned-' if pinned else '')+'awgn'
    driver='tools/wp2_qc_recycling_awgn.cpp'
    sources,work,env,exe=build([driver],driver=driver,flags=[f'-DNEON_QC_VISIT={84*epochs}'] if epochs else [])
    write_geometry(work,json.loads(layout_file.read_bytes()))
    folder,baseline=received_fixture(epochs)
    for k,h in baseline.items():
        if digest(folder/k)!=h: raise ValueError('Received samples differ from the frozen trace')
        shutil.copyfile(folder/k,work/k)
    subprocess.run([str(exe)],cwd=work,env=env,check=True)
    result=json.loads((work/'observed.json').read_bytes())
    result.update(source='Cycle-scheduled software model of the 267-check posterior RAM fabric and local check-state return, AWGN seed 28570723',
                  fixture_sha256=baseline,layout_sha256=digest(layout_file),geometry_sha256=digest(work/'geometry.bin'),
                  inputs_sha256={p:digest(ROOT/p) for p in sources+[plan,'tools/wp2_qc_recycling_awgn.py','tools/wp2_qc_recycling_fabric.py','tools/wp2_qc_recycling_paired.py']},
                  excludes='hardware input loader, synthesized stop/output logic and full RTL application throughput')
    dest=ROOT/'build'/name;dest.mkdir(exist_ok=True,parents=True)
    if epochs: result['word_revisit_clocks']=84*epochs
    if pinned: result['direct_helper_pin_reads']=58
    for f in ('observed.json','geometry.bin'): shutil.copyfile(work/f,dest/f)
    write_plan(ROOT/'results'/(name+'.json'),result)
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__);cli.add_argument('--paired',action='store_true')
    cli.add_argument('--permuted-epochs',type=int,choices=range(8,15))
    cli.add_argument('--pin-helper',action='store_true')
    args=cli.parse_args();main(args.paired,args.permuted_epochs,args.pin_helper)

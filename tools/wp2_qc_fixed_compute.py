"""Verify the 272 fixed check lanes with the real 356-clock state return."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import shutil

from common import DEFAULT_BIN,ROOT,digest,run_synthesis,run_tool,stage
from ooc import read_metrics
from wp2_hardware import XDC,publish
from wp2_qc_batch_impl import utilization
from wp2_qc_full import get_vectors
from wp2_qc_lane import oracle,packed
from wp2_qc_link_banks import allocation


RTL=['rtl/qc_fixed_compute.sv','rtl/qc_fixed_state.sv','rtl/qc_min_sum_lane.sv','rtl/qc_state38.sv']


def compressed(value):
    low=value&7;high=value>>3&7
    rank=28 if low==high else high*(high-1)//2+low
    return ((value>>11)&((1<<28)-1))<<10 | rank<<5 | (low if low==high else value>>6&31)


def vectors(work):
    source=get_vectors(True,True,True)
    raw=(source/'channel.bin').read_bytes()
    outer=(source/'outer.bin').read_bytes()
    stops=(source/'ordered.bin').read_bytes()
    rows,edges=allocation()
    ordered=[sorted((e for e in edges if e['consumer']==r),key=lambda e:e['bank']) for r in range(29)]
    events=defaultdict(dict)
    for slot,w in enumerate((0,5)):
        if stops[w]!=(5,7)[slot]: raise ValueError('Different frozen AWGN witness')
        values=[v if v<128 else v-256 for v in raw[w*65536:(w+1)*65536]]
        states=[[0]*256 for _ in rows]
        for turn in range(stops[w]):
            for r,banks in enumerate(ordered):
                width=64 if r<28 else 16
                groups=256//width
                for g in range(groups):
                    received=expected=new_states=0
                    for j in range(width):
                        z=g+groups*j
                        indices=[256*e['column']+(z+rows[r][e['read_edge']][1])%256 for e in banks]
                        operands=[values[v] for v in indices]+[0]*(29-len(indices))
                        after,state=oracle(operands,states[r][z],len(indices))
                        states[r][z]=state
                        after=[min(31,max(-31,v)) for v in after]
                        for pos,value in zip(indices,after): values[pos]=value
                        received|=packed(operands,6)<<(174*j)
                        expected|=packed(after,6)<<(174*j)
                        new_states|=compressed(state)<<(38*j)
                    t=28*slot+364*turn+12*r+g
                    engine=r//7
                    if engine in events[t]: raise ValueError('Overlapping physical checks')
                    events[t][engine]=(int(turn==0),len(banks),received,expected,new_states)
        decisions=bytes(values[(257*k)%58112]<0 for k in range(58112))
        if decisions!=outer[w*58112:(w+1)*58112]: raise ValueError('Independent C++ and scalar receiver disagree')
    with (work/'checks.hex').open('w',encoding='ascii',newline='\n') as f:
        for t,row in sorted(events.items()):
            for engine,(first,degree,received,expected,state) in sorted(row.items()):
                f.write(f'{t} {engine} {first} {degree} {received:x} {expected:x} {state:x}\n')
    return {name:digest(source/name) for name in ('channel.bin','outer.bin','ordered.bin')}


def main(mode,snapshot=None):
    name='wp2-qc-fixed-compute-'+mode
    tcl='vivado/qc_fixed_compute.tcl';tb='sim/tb_qc_fixed_compute.sv'
    files=RTL+['tools/wp2_qc_fixed_compute.py','tools/wp2_qc_lane.py','tools/wp2_qc_link_banks.py','results/wp2-qc-base.txt']
    files += [tb] if mode=='xsim' else [tcl,XDC]
    if mode=='ooc': files+=['vivado/internal-clock.xdc']
    work=stage(name,files)
    if snapshot:
        for filename in RTL: shutil.copyfile(Path(snapshot)/filename,work/filename)
    if mode=='xsim':
        expected=vectors(work)
        glbl=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
        run_tool(DEFAULT_BIN,'xvlog',['--sv',*RTL,tb,str(glbl)],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps','tb_qc_fixed_compute','glbl','-s','compute'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['compute','-R'],work,'sim.txt')
        if 'NEON_FIXED_COMPUTE_PASS checks=89088 edges=2549760' not in (work/'sim.txt').read_text(errors='replace'):
            raise ValueError((work/'sim.txt').read_text(errors='replace')[-1600:])
        publish(name,work,files,['checks.hex','compile.txt','elab.txt','sim.txt'],
                dict(source='Native XSim of all 272 arithmetic lanes with 144 Xilinx URAMs feeding their own state on every subsequent visit',
                     noise_seed=28570723,natural_words_zero_based=[0,5],iterations=[5,7],edges=2549760,completed_checks=89088,
                     checked_terminal_outer_bits=116224,receiver_fixture_sha256=expected,vendor_glbl_sha256=digest(glbl),
                     posterior_operands_supplied_by='Independent scalar six-bit decoder using the received LLRs',
                     errors=0,application_port_measured=False))
        return
    source=(work/RTL[0]).read_text()
    first=source.index('module neon_qc_fixed_check8')
    shell='rtl/qc_fixed_partition.sv'
    (work/shell).write_bytes(('(* black_box *) '+source[first:source.index(');',first)+2]+'\nendmodule\n'+
                             source[source.index('module neon_qc_fixed_compute('):]).encode())
    cluster_receipt=ROOT/'results/wp2-qc-fixed-compute-cluster.json'
    if mode=='ooc' and cluster_receipt.is_file():
        cluster=json.loads(cluster_receipt.read_bytes())
        if all(digest(work/f)==cluster['inputs_sha256'][f] for f in RTL+[XDC]):
            for f in ('cluster.dcp','cluster-utilization.rpt'):
                origin=ROOT/'build/wp2-qc-fixed-compute-cluster'/f
                if digest(origin)!=cluster['evidence_sha256'][f]: raise ValueError('Changed eight-check checkpoint or report')
                shutil.copyfile(origin,work/f)
    error=None
    try:
        retries=run_synthesis(work,tcl,[mode])
    except RuntimeError as e:
        error=str(e);retries=[]
    reports=['cluster-utilization.rpt','cluster.dcp','shell-utilization.rpt','linked-utilization.rpt','optimized-utilization.rpt',
             'demand.rpt','unit.dcp','utilization.rpt','route.rpt','timing.rpt','internal-paths.txt','drc.rpt','native.txt']
    logs=[s for s in reports if (work/s).is_file()]
    result=dict(source='Vivado 2019.1 native check arithmetic and local compressed state only',lanes=8 if mode=='cluster' else 272,
                linked_without_black_boxes='linked-utilization.rpt' in logs,routed='route.rpt' in logs,
                stages={s:utilization(work/s) for s in logs if 'utilization.rpt' in s},tool_error=error,
                excludes='posterior RAM, posterior transport, raw channel, admission, stopping, BCH/CRC and application output')
    if mode=='ooc': result['timing_boundary']='3.200 ns internal paths; external wide posterior buses have no board IO delay model'
    if result['routed']:
        result.update(metrics=read_metrics(work),register_paths=dict(s.split(' ',1) for s in (work/'internal-paths.txt').read_text().splitlines()))
    publish(name,work,files+[shell],logs+retries,result)
    if error: raise RuntimeError(error)


if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument('mode',choices=('xsim','cluster','ooc'))
    args.add_argument('--snapshot',help='reuse the exact arithmetic and state RTL frozen by the XSim run')
    options=args.parse_args();main(options.mode,options.snapshot)

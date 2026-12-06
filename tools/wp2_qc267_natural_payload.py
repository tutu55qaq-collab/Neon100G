"""Exercise the production BCH scan, correction readback and checked 512-bit output."""
import argparse
import json
import re
import shutil

from common import DEFAULT_BIN, ROOT, digest, run_synthesis, run_tool, stage
from wp2_hardware import publish
from wp2_payload import PAYLOAD_RTL
from wp2_qc267_byte_syndromes import RTL as GF, TABLE, write_gf
from wp2_qc267_natural_bch import K, ROWS, RTL as STORE, TABLES, TCL, tables
from wp2_qc_batch_impl import utilization


TOP='rtl/qc267_natural_payload.sv'
TB='sim/tb_qc267_natural_payload.sv'
MODULES=[STORE,GF,'rtl/qc_outer_bch.sv','rtl/fec_paired_payload.sv',*PAYLOAD_RTL,TOP]


def vectors(work):
    family='wp2-qc-parallel-payload-local-xsim'
    source=ROOT/'build'/family
    receipt=json.loads((ROOT/'results'/(family+'.json')).read_bytes())
    for filename in ('parallel-constituents.mem','parallel-flags.mem','parallel-app.mem'):
        if digest(source/filename)!=receipt['evidence_sha256'][filename]:
            raise ValueError('Independent fixture changed: '+filename)
        if filename!='parallel-constituents.mem': shutil.copyfile(source/filename,work/filename)
    # A direct inverse permutation is independent of the bank layout,
    # exceptional reads, and both hardware barrel rotations.
    inverse=pow(257,-1,K)
    order=[(inverse*v)%K for v in range(K)]
    with (source/'parallel-constituents.mem').open() as data,(work/'natural-input.mem').open('w') as out:
        for _ in range(2*255):
            stream=bytearray()
            for g in range(57):
                size=824 if g==56 else 1023
                bits=format(int(next(data),16),f'0{size}b')[-size:][::-1]
                stream.extend(bits.encode())
            natural=bytearray(stream[k] for k in order)
            for pos in range(0,K,512):
                out.write(f'{int(natural[pos:pos+512][::-1],2):0128x}\n')
        if next(data,None) is not None: raise ValueError('Unexpected extra BCH constituent')


def main(mode):
    name='wp2-qc267-natural-payload-offset-pipe-'+mode
    files=MODULES+[TB,TCL,'vivado/internal-clock.xdc','rtl/qc_outer_masks.svh','rtl/qc_outer_log.mem',
        'rtl/qc_outer_roots.mem','tools/wp2_qc267_natural_payload.py','tools/wp2_qc267_natural_bch.py',
        'tools/wp2_qc267_byte_syndromes.py']
    work=stage(name,files);mapping=tables(work);write_gf(work);files.extend([TABLE,ROWS,TABLES])
    sv=[f for f in MODULES if f.endswith('.sv')]
    if mode=='xsim':
        vectors(work)
        run_tool(DEFAULT_BIN,'xvlog',['--sv',*sv,TB],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_natural_payload','-s','payload'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['payload','-R'],work,'sim.txt')
        log=(work/'sim.txt').read_text(errors='replace')
        if 'QC267_NATURAL_PAYLOAD_PASS' not in log: raise ValueError(log[-1500:])
        cases=[{k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',row)} for row in re.findall(r'^QC267_NATURAL_PAYLOAD (.+)$',log,re.M)]
        if len(cases)!=2 or [x['accepted'] for x in cases]!=[512,508]: raise ValueError('Incomplete delivery')
        for row in cases: row['application_gbps']=row['bytes']*8*.3125/row['ticks']
        logs=['compile.txt','elab.txt','sim.txt','natural-input.mem','parallel-flags.mem','parallel-app.mem']
        result=dict(source='Native XSim from sequential natural inner hard decisions to actual CRC-checked payload bytes',
            cases=cases,includes_inner_qc_decode=False,accepted_byte_mismatches=0)
    else:
        script=(work/TCL).read_text().replace('read_verilog -sv rtl/qc267_natural_bch.sv','read_verilog -sv {'+' '.join(sv)+'}').replace('-top neon_qc267_natural_bch','-top neon_qc267_natural_payload')
        (work/TCL).write_text(script)
        logs=run_synthesis(work,TCL,[])+['native.txt','synthesized.rpt','utilization.rpt','route.rpt','timing.rpt','drc.rpt','internal-paths.txt','internal-setup.rpt','internal-hold.rpt','natural.dcp']
        result=dict(source='Vivado 2019.1 SLR2 routed natural BCH gather, locator, correction replay, records, CRC and 512-bit output',
            resources=utilization(work/'utilization.rpt'),internal_ns=dict(line.split() for line in (work/'internal-paths.txt').read_text().splitlines()))
    result['geometry']={**mapping,'ticket_halves':4,'parallel_correction_readback':True}
    publish(name,work,files,logs,result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['xsim','ooc']);main(parser.parse_args().mode)

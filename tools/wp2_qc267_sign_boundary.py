"""Test the production SLL packing, exact QC and sixth-BCH verdicts at the controller."""
import argparse
import json
from pathlib import Path
import re
import shutil

from common import DEFAULT_BIN, ROOT, digest, run_tool, stage
from wp2_hardware import publish


def main(source):
    name='wp2-qc267-sign-boundary-xsim'
    bench='sim/tb_qc267_sign_boundary.sv'
    files=[bench,'tools/wp2_qc267_sign_boundary.py']
    work=stage(name,files)
    manifest=json.loads((source/'production.json').read_bytes())
    frozen=manifest['files']
    if any(digest(source/p)!=h for p,h in frozen.items()):
        raise ValueError('Changed production sources')
    modules=['rtl/'+n+'.sv' for n in ('qc_cyclic_admission','qc267_control','qc267_tile_ingress',
        'qc267_quad_delay','qc267_quad_checks','qc267_quad_stop','qc267_sign_store','qc267_column_probe',
        'qc267_sixth_store','qc267_natural_retirement','qc267_hard_terminal','qc267_receiver')]
    tables=['rtl/'+n+'.svh' for n in ('qc267_column_equations','qc267_sign_layout','qc267_stop_offset','qc267_sign_export')]
    for p in modules+tables:
        (work/p).parent.mkdir(exist_ok=True)
        shutil.copyfile(source/p,work/p)
        if digest(work/p)!=frozen[p]: raise ValueError('Changed boundary RTL '+p)
    source_stubs=(source/'rtl/qc267_stubs.sv').read_text()
    external={'neon_qc_recycling_inner','neon_qc267_first_use','neon_qc267_ingress_pairs','neon_qc267_natural_payload'}
    stubs={m.group(1):m.group(0) for m in re.finditer(r'module (\w+)\b.*?endmodule',source_stubs,re.S)}
    stub='rtl/external_stubs.sv'
    (work/stub).write_text('\n'.join(stubs[n] for n in sorted(external))+'\n')
    original='wp2-qc267-stream-terminal-g10-banked-xsim'
    fixture=ROOT/'build'/original/'terminal.hex'
    ref=json.loads((ROOT/'results'/(original+'.json')).read_bytes())['evidence_sha256']
    if digest(fixture)!=ref['terminal.hex'] or digest(source/'geometry.bin')!=ref['geometry.bin']:
        raise ValueError('Fixture and production last-pin geometry differ')
    with fixture.open() as src,(work/'boundary.hex').open('w') as dst:
        for line in src:
            values=line.split()
            dst.write(' '.join(values[i] for i in (0,1,6,7,8,9))+'\n')
    run_tool(DEFAULT_BIN,'xvlog',['--sv',stub,*modules,bench],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_sign_boundary','-s','boundary'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['boundary','-R'],work,'sim.txt')
    log=(work/'sim.txt').read_text(errors='replace')
    if 'QC267_SIGN_BOUNDARY_PASS qc=40 sixth=16 forward=2 feedback=2' not in log: raise ValueError(log[-1800:])
    publish(name,work,files+modules+tables+[stub],['sim.txt','elab.txt','compile.txt','boundary.hex'],
            dict(source='XSim with independent last CNU signs injected at the production SLR3 output pins',
                 production_sha256=manifest['rtl_sha256'],fixture_sha256=ref['terminal.hex'],hard_sign_bits=2478,
                 qc_decisions=40,sixth_bch_decisions=16,return_deadline=835,mismatches=0,includes_inner_decode=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('physical_work',type=Path)
    main(parser.parse_args().physical_work)

"""Compare the specialized physical verdict with the parameterized production instance."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

from common import DEFAULT_BIN,ROOT,digest,run_tool,stage
from wp2_hardware import publish
from wp2_qc267_terminal_parts import ORIGINAL,lower,verdict_partitions


def main(snapshot):
    name='wp2-qc267-verdict-partitions-xsim'
    bench='sim/tb_qc267_verdict_parts.sv'
    files=[bench,'tools/wp2_qc267_verdict_xsim.py','tools/wp2_qc267_terminal_parts.py',
           'sim/vectors/qc267-superframes.json']
    work=stage(name,files);manifest=json.loads((snapshot/'production.json').read_bytes())
    for f in ORIGINAL:
        if digest(snapshot/f)!=manifest['files'][f]: raise ValueError('Different frozen source '+f)
        (work/f).parent.mkdir(exist_ok=True);shutil.copyfile(snapshot/f,work/f)
    mapping=lower(work)
    parameter=mapping['verdict_parameters']
    more=verdict_partitions(work,(work/'rtl/terminal_verdict.sv').read_text())
    reference='rtl/verdict_reference.sv'
    original=(work/'rtl/qc267_verdict.sv').read_text().replace('module neon_qc267_verdict','module verdict_reference',1)
    (work/reference).write_text(original)
    archive=ROOT/'sim/vectors/qc267-superframes.zip'
    vector_manifest=json.loads((work/files[-1]).read_bytes())
    if digest(archive)!=vector_manifest['bundle_sha256']: raise ValueError('Changed frozen inputs')
    with ZipFile(archive) as z: q4=z.read('adaptive-q4.bin')
    if sha256(q4).hexdigest()!=vector_manifest['files']['adaptive-q4.bin']['sha256']:
        raise ValueError('Changed received words')
    with (work/'hard.hex').open('w') as output:
        for i in range(120):
            hard=bytearray(8192);word=q4[i*32768:(i+1)*32768]
            if i%5:
                for bit in range(65536): hard[bit//8]|=((word[bit//2]>>(4*(bit%2)+3))&1)<<(bit%8)
            output.write(hard[::-1].hex()+'\n')
    (work/'parameters.txt').write_text(str(parameter['SNAP'])+'\n')
    header='sim/verdict_parameters.svh'
    text=f"localparam SNAP={parameter['SNAP']},GROUPS={parameter.get('GROUPS',12)};\n"
    if 'GROUPS' in parameter: text+='`define QC267_VERDICT_GROUPS\n'
    (work/header).write_text(text)
    rtl=['rtl/qc267_control.sv','rtl/qc267_syndrome.sv','rtl/qc_outer_probe.sv',reference,
         *[p for p in more if not p.endswith('stubs.sv')]]
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*rtl,bench],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_verdict_parts','-s','verdict'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['verdict','-R'],work,'sim.txt')
    log=(work/'sim.txt').read_text()
    match=re.search(r'QC267_VERDICT_PASS ticks=(\d+) groups=(\d+) verdicts=(\d+)',log)
    if not match: raise ValueError(log[-1100:])
    ticks,groups,verdicts=map(int,match.groups())
    publish(name,work,[*files,*ORIGINAL,*more,reference,header],['compile.txt','elab.txt','sim.txt','hard.hex','parameters.txt'],
            dict(source='Native XSim comparison of specialized physical leaves against the original explicitly parameterized verdict',
                 production_sha256=manifest['rtl_sha256'],parameters=parameter,clocks=ticks,
                 known_constituents=groups,checked_live_stop_slots=verdicts,mismatches=0))


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__);parser.add_argument('snapshot',type=Path);main(parser.parse_args().snapshot)

"""Measure native retirement RAM occupancy with independently frozen stop counts."""
import argparse
import json
import re
from zipfile import ZipFile

from common import DEFAULT_BIN,ROOT,digest,run_tool,stage
from wp2_hardware import publish
from wp2_qc_parallel import RTL as BACKEND


def main(groups,tickets):
    name=f'wp2-qc267-ticket-capacity-g{groups}-t{tickets}-xsim'
    bench='sim/tb_qc267_ticket_capacity.sv'
    rtl=['rtl/qc267_retirement.sv','rtl/qc267_receiver.sv','rtl/qc267_control.sv','rtl/qc_cyclic_admission.sv',
         'rtl/qc_pair_buffer.sv',*BACKEND]
    files=[*rtl,bench,'tools/wp2_qc267_ticket_capacity.py','sim/vectors/qc267-superframes.json',
           'results/wp2-qc-parallel-payload-local-xsim.json']
    work=stage(name,files)
    record=json.loads((work/files[-1]).read_bytes())
    original=ROOT/'build/wp2-qc-parallel-payload-local-xsim/parallel-constituents.mem'
    if digest(original)!=record['evidence_sha256'][original.name]: raise ValueError('Changed BCH constituent fixture')
    with original.open() as src,(work/'received-bch.hex').open('w') as target:
        for _ in range(255*57): target.write(next(src))
    manifest=json.loads((work/files[-2]).read_bytes())
    archive=ROOT/'sim/vectors/qc267-superframes.zip'
    if digest(archive)!=manifest['bundle_sha256']: raise ValueError('Changed received stopping counts')
    with ZipFile(archive) as z: stops=z.read('adaptive-iterations.bin')
    (work/'rounds.hex').write_text(''.join(f'{n:x}\n' for n in stops))
    header='sim/ticket_parameters.svh';(work/header).write_text(f'localparam GROUPS={groups};\n')
    src=work/rtl[0];body=src.read_text()
    if body.count('parameter TICKETS=16')!=1: raise ValueError('Unexpected native ticket geometry')
    src.write_text(body.replace('parameter TICKETS=16',f'parameter TICKETS={tickets}'))
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*[f for f in rtl if f.endswith('.sv')],bench],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_ticket_capacity','-s','capacity'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['capacity','-R'],work,'sim.txt')
    rows=re.findall(r'QC267_TICKET mode=(\d) peak=(\d+),(\d+),(\d+) stalls=(\d+) blocked_visits=(\d+)',(work/'sim.txt').read_text())
    if len(rows)!=2: raise ValueError((work/'sim.txt').read_text()[-800:])
    result=[dict(mode='adaptive' if int(m) else 'forced',peak_by_lane=list(map(int,(a,b,c))),
                 stalled_input_clocks=int(s),visits_without_ticket=int(v)) for m,a,b,c,s,v in rows]
    publish(name,work,[*files,header],['compile.txt','elab.txt','sim.txt','rounds.hex','received-bch.hex'],
            dict(source='Native XSim of buffer credits, actual admission, ordered retirement and BCH/CRC consumer with replayed stop decisions',
                 production_throughput_evidence=False,groups=groups,tickets_per_bank=tickets,cases=result))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--groups',type=int,choices=(10,12),default=10)
    p.add_argument('--tickets',type=int,choices=range(8,17),default=16)
    a=p.parse_args();main(a.groups,a.tickets)

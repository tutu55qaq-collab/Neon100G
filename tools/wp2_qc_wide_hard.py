"""Measure the wide engine's final-sign memories at their actual 16-context width."""
import argparse
import random
from common import DEFAULT_BIN, run_synthesis, run_tool, stage
from wp2_hardware import XDC, publish
from wp2_qc_batch_impl import utilization
from wp2_qc_link_banks import allocation


def main(physical):
    rtl=['rtl/qc_wide_post.sv','rtl/qc_hard_snapshot256.sv']
    tcl='vivado/qc_storage_cut.tcl';tb='sim/tb_qc_hard_snapshot256.sv'
    files=rtl+['rtl/qc_link_layout.svh','rtl/qc_matrix_geometry.svh','results/wp2-qc-base.txt',
               'tools/wp2_qc_wide_hard.py']+([XDC,tcl] if physical else [tb])
    name='wp2-qc-main256-hard-'+('synth' if physical else 'xsim')
    work=stage(name,files)
    if physical:
        retries=run_synthesis(work,tcl,['final-hard256'])
        publish(name,work,files,['native.txt','utilization.rpt','hierarchy.rpt','storage.dcp',*retries],
                dict(source='Native Vivado 2019.1 all 29 main final-sign banks and one full capture, 16 contexts',
                     metrics=utilization(work/'utilization.rpt'),word_bits=65536,application_port_measured=False))
        return
    rows,links=allocation()
    last={a['column']:a for a in sorted(links,key=lambda x:x['consumer'])}
    rng=random.Random(0x65a100);mask=(1<<256)-1
    with (work/'layers.hex').open('w',encoding='ascii',newline='\n') as source,(work/'natural.hex').open('w',encoding='ascii',newline='\n') as target:
        for w in range(21):
            samples=[[rng.getrandbits(256) for _ in range(29)] for row in rows]
            for values in samples:
                packed=sum(((v>>j)&1)<<(29*j+b) for b,v in enumerate(values) for j in range(256))
                source.write(f'{packed:01856x}\n')
            natural=0
            for c,a in last.items():
                r=a['consumer'];shift=rows[r][a['read_edge']][1];v=samples[r][a['bank']]
                natural|=(((v<<shift)|(v>>(256-shift)))&mask)<<(256*c)
            target.write(f'{natural:016384x}\n')
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*rtl,tb],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc_hard_snapshot256','-s','hard'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['hard','-R'],work,'sim.txt')
    if 'NEON_HARD256_PASS words=21 bits=1376256' not in (work/'sim.txt').read_text(errors='replace'):
        raise ValueError('Incomplete wide sign capture regression')
    publish(name,work,files,['compile.txt','elab.txt','sim.txt','natural.hex','layers.hex'],
            dict(source='Native XSim, simultaneous writes and snapshots vs natural-index final occurrences',
                 contexts=16,words=21,compared_natural_signs=1376256,bit_mismatches=0))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=('xsim','synth'))
    main(p.parse_args().mode=='synth')

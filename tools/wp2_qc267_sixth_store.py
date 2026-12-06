"""Check that sixth-pass capture, two SLL stages and GF verdict finish by phase 79."""
import json
from common import DEFAULT_BIN,run_tool,stage
from wp2_hardware import publish
from wp2_qc267_column_probe import generate as equations
from wp2_qc267_sign_store import generate as layout_table
from wp2_qc267_stream_terminal import vectors
from wp2_qc267_geometry import LEAD
from wp2_qc_recycling_awgn import physical_layout,write_geometry

RTL=['rtl/qc267_sign_store.sv','rtl/qc267_column_probe.sv','rtl/qc267_sixth_store.sv']
TB='sim/tb_qc267_sixth_store.sv'


def main():
    name='wp2-qc267-sixth-store-xsim'
    files=[*RTL,TB,'tools/wp2_qc267_sixth_store.py','tools/wp2_qc267_sign_store.py',
           'tools/wp2_qc267_column_probe.py','tools/wp2_qc267_byte_syndromes.py',
           'tools/wp2_qc267_stream_terminal.py','tools/wp2_qc267_stream_checks.py',
           'tools/wp2_qc267_geometry.py','tools/wp2_qc_recycling_awgn.py',
           'tools/wp2_qc267_natural_bch.py','results/wp2-qc-base.txt','sim/vectors/qc267-superframes.json']
    work=stage(name,files);layout=json.loads(physical_layout(True,10,True,24)[0].read_bytes())
    write_geometry(work,layout);geo=layout_table(work,layout['schedule']);equations(work)
    files+=['rtl/qc267_sign_layout.svh','rtl/qc267_column_equations.svh']
    snap=LEAD+max(layout['schedule']['starts'])+84+8+1
    counts=vectors(work,layout,snap,0)
    with (work/'terminal.hex').open() as src,(work/'sixth.hex').open('w') as out:
        for row in src:
            fields=row.split()
            out.write(' '.join(fields[i] for i in (0,1,8,9))+'\n')
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*RTL,TB],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_sixth_store','-s','sixth'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['sixth','-R'],work,'sim.txt')
    log=(work/'sim.txt').read_text(errors='replace')
    if 'QC267_SIXTH_STORE_PASS decisions=8' not in log: raise ValueError(log[-1800:])
    publish(name,work,files,['sim.txt','compile.txt','elab.txt','sixth.hex','geometry.bin'],
            dict(source='Native XSim, last CNU pins across two forward and two return registers, checked on the real sixth-pass deadline',
                 natural_words=counts['natural_words'],sixth_decisions=counts['sixth_decisions'],mismatches=0,
                 correct_outer=counts['live_sixth_outer_clean'],geometry=geo))


if __name__=='__main__': main()

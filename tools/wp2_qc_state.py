"""Verify the lossless 38-bit check-message format at both active degrees."""
import re
from common import DEFAULT_BIN, run_tool, stage
from wp2_hardware import publish


def main():
    name = 'wp2-qc-batch-state38-xsim'
    source = 'rtl/qc_state38.sv'
    bench = 'sim/tb_qc_state38.sv'
    files = [source,bench,'tools/wp2_qc_state.py']
    work = stage(name,files)
    run_tool(DEFAULT_BIN,'xvlog',['--sv',source,bench],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--timescale','1ns/1ps','tb_qc_state38','-s','check_state'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['check_state','-R'],work,'sim.txt')
    match = re.search(r'NEON_QC_STATE_PASS states=(\d+) messages=(\d+)',(work/'sim.txt').read_text(errors='replace'))
    if not match or list(map(int,match.groups())) != [36*30*(28+29),36*30*(28**2+29**2)]:
        raise ValueError('Incomplete check-state coverage')
    publish(name,work,files,['compile.txt','elab.txt','sim.txt'],dict(source='Native Vivado 2019.1 XSim',
            stored_bits=38,states=int(match[1]),edge_messages=int(match[2]),sign_and_magnitude_mismatches=0,
            coverage='Every pair of sorted 3-bit minima, each exceptional edge, both degrees, zero, all ones and every independent sign basis vector'))


if __name__=='__main__':
    main()

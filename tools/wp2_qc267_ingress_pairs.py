"""Check all physical input banks, elastic responses, wraparound and natural pair ordering."""
import re
from common import DEFAULT_BIN,stage,run_tool
from wp2_hardware import publish
from wp2_qc267_ring import RTL as RING

RTL=[*RING,'rtl/qc_pair_buffer.sv','rtl/qc267_ingress_pairs.sv']
TB='sim/tb_qc267_ingress_pairs.sv'


def main():
    name='wp2-qc267-ingress-pairs-xsim';files=[*RTL,TB,'tools/wp2_qc267_ingress_pairs.py']
    work=stage(name,files);glbl=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*RTL,TB,str(glbl)],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','-L','unisims_ver','tb_qc267_ingress_pairs','glbl','-s','front'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['front','-R'],work,'sim.txt')
    log=(work/'sim.txt').read_text(errors='replace')
    mark=re.search(r'QC267_INGRESS_PAIRS_PASS chunks=(\d+) ticks=(\d+) backpressure=(\d+) held=(\d+)',log)
    if not mark: raise ValueError(log[-1400:])
    chunks,ticks,blocked,held=map(int,mark.groups())
    publish(name,work,files,['compile.txt','elab.txt','sim.txt'],dict(source='Native XSim using 28 URAM288_BASE banks with both output registers enabled',
            complete_words=37,checked_llrs=16*chunks,clocks=ticks,forced_output_stall=3600,
            observed_input_backpressure=blocked,held_output_cycles=held,mismatches=0))


if __name__=='__main__': main()

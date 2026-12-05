"""Check column-pair ordering and measure the actual FIFO/scheduler/BCH interface shell."""
import argparse
import re
from common import DEFAULT_BIN,stage,run_tool
from wp2_hardware import publish,XDC
from wp2_qc_full import RTL


def run(shell):
    if shell:
        name='wp2-qc-banked-input-shell-synth';tcl='vivado/qc_full.tcl'
        files=RTL+['tools/wp2_qc_pair_buffer.py',XDC,tcl];work=stage(name,files)
        src=(work/'rtl/qc_matrix_engine.sv').read_text();start=src.index('module neon_qc_matrix_engine')
        stub='rtl/qc_engine_shell.sv';(work/stub).write_text('(* black_box *) '+src[start:src.index(');',start)+2]+'\nendmodule\n',encoding='ascii')
        run_tool(DEFAULT_BIN,'vivado',['-mode','batch','-nolog','-nojournal','-source',tcl,'-tclargs','interface-shell'],work,'native.txt')
        report=(work/'utilization.rpt').read_text(errors='replace')
        data={}
        for key,label in (('lut','CLB LUTs'),('uram','URAM'),('bram36','Block RAM Tile'),('dsp','DSPs')):
            found=re.search(r'^\|\s*'+label+r'\s*\*?\s*\|\s*([\d,.]+)',report,re.M)
            if not found: raise ValueError('Missing shell primitive '+label)
            data[key]=float(found[1].replace(',',''))
        publish(name,work,files+[stub],['utilization.rpt','hierarchy.rpt','native.txt','interface.dcp'],dict(
                source='Vivado 2019.1 interface shell synthesis, two inner word engines black-boxed',metrics=data,unresolved_word_engines=2))
    else:
        name='wp2-qc-pair-buffer-xsim';files=['rtl/qc_pair_buffer.sv','sim/tb_qc_pair_buffer.sv','tools/wp2_qc_pair_buffer.py']
        work=stage(name,files)
        run_tool(DEFAULT_BIN,'xvlog',['--sv',*files[:2]],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--timescale','1ns/1ps','tb_qc_pair_buffer','-s','buffer'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['buffer','-R'],work,'sim.txt')
        log=(work/'sim.txt').read_text(errors='replace');mark=re.search(r'NEON_PAIR_PASS ([^\r\n]+)',log)
        if not mark: raise ValueError(log[-1400:])
        publish(name,work,files,['compile.txt','elab.txt','sim.txt'],dict(source='XSim ready/valid FIFO-to-column-pair boundary',
                chunk_mismatches=0,counters={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',mark[1])}))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--shell',action='store_true');run(p.parse_args().shell)

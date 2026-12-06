"""Check the registered column permutation and both physical UltraRAM output registers."""
import argparse
import json
import re
import shutil

from common import DEFAULT_BIN, ROOT, digest, run_synthesis, run_tool, stage
from ooc import read_metrics
from wp2_hardware import publish


RTL=['rtl/llr_rate_fifo.sv','rtl/qc_column_reorder.sv','rtl/qc_cyclic_channel.sv']
RUNNER='tools/wp2_qc267_ring.py'


def simulate(case,variant):
    elastic=variant!='local'
    previous='wp2-qc-recycling-channel-column-'+case+'-xsim'
    name='wp2-qc267-'+variant+'-ring-'+case+'-xsim'
    bench='sim/tb_qc_cyclic_channel.sv'
    files=[*RTL,bench,RUNNER,'results/'+previous+'.json']
    work=stage(name,files)
    reference=json.loads((work/files[-1]).read_bytes())
    for f in ('ingress.txt','requests.hex'):
        source=ROOT/'build'/previous/f
        if digest(source)!=reference['evidence_sha256'][f]: raise ValueError('Changed reference '+f)
        if f=='ingress.txt': shutil.copyfile(source,work/f)
        else:
            with (work/f).open('wb') as dst,source.open('rb') as src:
                dst.write(b'0 0 0 0\n'*(2+elastic))
                shutil.copyfileobj(src,dst)
    glbl=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*RTL,bench,str(glbl)],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','-L','unisims_ver',
        'tb_qc267_'+variant+'_ring','glbl','-s','channel'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['channel','-R'],work,'sim.txt')
    if 'chunks=1044480 releases=255' not in (work/'sim.txt').read_text():
        raise RuntimeError((work/'sim.txt').read_text()[-1100:])
    publish(name,work,files,['compile.txt','elab.txt','sim.txt','ingress.txt','requests.hex'],
        dict(source='Native XSim with URAM288_BASE and the 255-word physical address/readback trace',
            checked_llrs=16711680,bank_collisions=0,backpressure_cycles=0,
            extra_reorder_cycles=2,elastic_link_cycles=int(elastic),request_to_checked_cycles=3))


def route(variant,margin=False):
    tcl='vivado/wp2_unit.tcl'
    files=[*RTL,tcl,'vivado/group.xdc',RUNNER]
    name='wp2-qc267-'+variant+'-ring-'+('margin-' if margin else '')+'ooc'
    work=stage(name,files)
    retries=run_synthesis(work,tcl,['neon_qc_column_channel',variant,*(['margin'] if margin else [])])
    metrics=read_metrics(work)
    paths=dict(line.split(' ',1) for line in (work/'internal-paths.txt').read_text().splitlines())
    registers=(work/'uram-registers.txt').read_text().splitlines()
    if len(registers)!=28 or any(line.split()[-2:]!=['TRUE','TRUE'] for line in registers):
        raise ValueError('Routed URAM registers differ from the selected geometry')
    logs=['native.txt','utilization.rpt','timing.rpt','route.rpt','drc.rpt','unit.dcp',
          'internal-paths.txt','internal-setup.rpt','uram-registers.txt']
    publish(name,work,files,logs+retries,dict(source='Vivado 2019.1 SLR3 registered 28-bank ingress',
        metrics=metrics,internal_paths=paths,registered_physical_banks=len(registers),
        implementation_setup_margin_ns=.220 if margin else 0,report_clock_period_ns=3.200,
        passed=(float(paths['setup_slack_ns'])>=.150 and float(paths['hold_slack_ns'])>=.020 and
            metrics['route_errors']==0 and metrics['routable_nets']==metrics['routed_nets'])))


def stall_test():
    bench='sim/tb_qc_cyclic_channel.sv'
    files=[*RTL,bench,RUNNER]
    name='wp2-qc267-clustered-ring-stalls-xsim'
    work=stage(name,files)
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*RTL,bench],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_reorder_stalls','-s','stalls'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['stalls','-R'],work,'sim.txt')
    found=re.search(r'QC267_SKID_PASS chunks=24576 cycles=(\d+) held=(\d+) blocked=(\d+)',(work/'sim.txt').read_text())
    if not found: raise ValueError((work/'sim.txt').read_text()[-1200:])
    cycles,held,blocked=map(int,found.groups())
    publish(name,work,files,['compile.txt','elab.txt','sim.txt'],
            dict(source='Native XSim, 28-chunk reordering and its elastic link under forced downstream stalls',
                 checked_llrs=393216,cycles=cycles,held_output_cycles=held,blocked_input_cycles=blocked,
                 forced_stall_cycles=500,mismatches=0))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=['forced','adaptive','ooc','stalls'])
    pipeline=p.add_mutually_exclusive_group()
    pipeline.add_argument('--elastic',action='store_true')
    pipeline.add_argument('--credit',action='store_true')
    pipeline.add_argument('--clustered',action='store_true')
    p.add_argument('--setup-margin',action='store_true',help='close with 0.220 ns extra setup uncertainty, then report at 3.200 ns')
    args=p.parse_args()
    variant='clustered' if args.clustered else 'credit' if args.credit else 'elastic' if args.elastic else 'local'
    if args.setup_margin and args.mode!='ooc': p.error('Setup margin applies to OOC implementation')
    if args.mode=='stalls': stall_test()
    elif args.mode=='ooc': route(variant,args.setup_margin)
    else: simulate(args.mode,variant)

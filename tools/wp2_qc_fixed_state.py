"""Implement a direct local state return for all 272 lanes and charge remaining posterior ports."""
import argparse
from collections import Counter
from hashlib import sha256
import re

from common import DEFAULT_BIN, ROOT, digest, run_tool, stage, write_plan
from ooc import read_metrics
from wp2_hardware import XDC, publish
from wp2_qc_phase_endpoints import issue
from wp2_qc_segmented_ports import PERIOD, VISIT, banks, demands, pack, ultra_selection


def plan():
    state = Counter()
    source_lane = set()
    for layer in range(29):
        for z in range(256):
            tick, lane = issue(layer, z)
            w, r = tick+8, tick+VISIT
            if r-w != 356 or (tick % PERIOD, lane) in source_lane:
                raise ValueError('A lane does not have a unique 356-clock state return')
            source_lane.add((tick % PERIOD, lane))
            state[w%PERIOD, r%PERIOD, r//PERIOD-w//PERIOD] += 38
    posterior = demands() - state
    if sum(state.values()) != 7424*38 or sum(posterior.values()) != 830*256*6:
        raise ValueError('Wrong local or remote traffic total')
    packets, _, _, flight = pack(posterior, slack=1, seed=0)
    selected = ultra_selection(packets, limit=120)
    up, bp = [], []
    for i, ((w, r, age), _, bits) in enumerate(packets):
        if not w < r + age*PERIOD < w + 16*PERIOD:
            raise ValueError('Posterior is overwritten before use')
        if i in selected:
            up.append((w, r, (i, 0)))
        else:
            bp.append((w, r, (i, 0)))
            if bits > 36:
                bp.append((w, r, (i, 1)))
    nu, umap = banks(up)
    nb, bmap = banks(bp)
    signature = sha256()
    for i, packet in enumerate(packets):
        locations = (umap.get((i,0),-1),bmap.get((i,0),-1),bmap.get((i,1),-1))
        signature.update(repr((packet,locations)).encode('ascii'))
    record = dict(source='Frozen graph, constructive port assignment with every old check message returned to its own physical lane',
                  active_checks_each_visit=len(source_lane),local_bits_each_visit=sum(state.values()),direct_bus_bits=272*38,
                  local_uram=144,local_active_clocks_to_return=356,local_data_selector_inputs=1,
                  remaining_posterior_bits_each_visit=sum(posterior.values()),posterior_uram=nu,posterior_ramb18=nb,
                  peak_posterior_bits_in_endpoint_registers=max(flight),posterior_layout_sha256=signature.hexdigest(),
                  total_state_uram=144+nu,total_state_bram36=(nb+1)//2,
                  state_plus_measured_interface_uram=144+nu+16,state_plus_measured_interface_bram36=(nb+1)//2+36,
                  graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),implementation_sha256=digest(ROOT/'rtl/qc_fixed_state.sv'),
                  excludes='posterior endpoint selectors, check arithmetic, admission, decision storage and physical integration')
    file = ROOT/'results/wp2-qc-fixed-state-plan.json'
    write_plan(file,record)
    print({k:record[k] for k in ('local_uram','posterior_uram','posterior_ramb18','state_plus_measured_interface_uram','state_plus_measured_interface_bram36')},flush=True)
    return packets,umap,bmap,nu,nb


def main(mode,registered=False):
    plan()
    if mode=='plan':
        return
    rtl='rtl/qc_fixed_state.sv'
    tb='sim/tb_qc_fixed_state.sv'
    tcl='vivado/wp2_unit.tcl'
    name='wp2-qc-fixed-state-'+('registered-' if registered else '')+mode
    files=[rtl,'results/wp2-qc-base.txt','results/wp2-qc-fixed-state-plan.json','tools/wp2_qc_fixed_state.py']
    files+=([tb] if mode=='xsim' else [tcl,XDC])
    work=stage(name,files)
    if mode=='xsim':
        globals_file=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
        run_tool(DEFAULT_BIN,'xvlog',['--sv',rtl,tb,str(globals_file)],work,'compile.txt')
        bench='tb_qc_registered_state' if registered else 'tb_qc_fixed_state'
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps',bench,'glbl','-s','local'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['local','-R'],work,'sim.txt')
        match=re.search(r'NEON_FIXED_STATE_PASS bits=(\d+) pauses=(\d+)',(work/'sim.txt').read_text(errors='replace'))
        if not match or int(match[1])!=2*(1130-356)*10336:
            raise ValueError('Incomplete independent comparison of URAM primitive outputs')
        publish(name,work,files,['compile.txt','elab.txt','sim.txt'],dict(source='Native XSim with 144 Xilinx URAM288_BASE primitives, actual addresses and 272 distinct check records',
                compared_state_bits=int(match[1]),pause_clocks=int(match[2]),reset_epochs=2,mismatches=0,
                vendor_glbl_sha256=digest(globals_file),registered_endpoints=registered))
    else:
        run_tool(DEFAULT_BIN,'vivado',['-mode','batch','-nolog','-nojournal','-source',tcl,'-tclargs','neon_qc_fixed_state',str(int(registered))],work,'native.txt')
        paths=dict(s.split(' ',1) for s in (work/'internal-paths.txt').read_text().splitlines())
        publish(name,work,files,['native.txt','unit.dcp','utilization.rpt','timing.rpt','route.rpt','drc.rpt','internal-paths.txt'],
                dict(source='Vivado 2019.1 SLR3 placement and routing of the entire local check-state return only',
                     metrics=read_metrics(work),register_paths=paths,clock_ns=3.2,application_port_measured=False,
                     registered_endpoints=registered))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('plan','xsim','ooc'))
    parser.add_argument('--registered',action='store_true',help='route each URAM data bit between real flip-flops and preserve the 356-clock return')
    args=parser.parse_args();main(args.mode,args.registered)

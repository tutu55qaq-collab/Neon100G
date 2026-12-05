"""Link and implement all 264 check lanes and their shared posterior/message memories."""
import argparse
import json
import re
import shutil
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage
from wp2_hardware import XDC, publish
from wp2_qc_batch_update import WORD_RTL


def utilization(path):
    report = path.read_text(errors='replace')
    counts = {}
    for key, label in [('lut','CLB LUTs'),('lutram','LUT as Distributed RAM'),('ff','CLB Registers'),
                       ('uram','URAM'),('bram36','Block RAM Tile'),('dsp','DSPs')]:
        match = re.search(r'^\|\s*'+label+r'\s*\*?\s*\|\s*([\d,.]+)', report, re.M)
        if not match:
            raise ValueError('Missing technology utilization for '+label)
        counts[key] = float(match[1].replace(',',''))
    return counts


def main(strided=False,variant='original',state38=False,resource_gate=False):
    suffix = '-strided' if strided else ''
    bank_tag='' if variant=='original' else '-'+variant
    state_tag='-state38' if state38 else ''
    unit = 'wp2-qc-batch-word8'+suffix+bank_tag+'-synth'
    name = 'wp2-qc-batch264'+suffix+state_tag+bank_tag+('-gated' if resource_gate else '')+'-linked-ooc'
    simulation = 'wp2-qc-batch2x8'+suffix+state_tag+bank_tag+'-word-update-xsim'
    receipt = json.loads((ROOT/'results'/(unit+'.json')).read_bytes())
    simulated = json.loads((ROOT/'results'/(simulation+'.json')).read_bytes())
    tcl = 'vivado/qc_batch_synth.tcl'
    files = WORD_RTL+['rtl/qc_batch_update.sv','rtl/qc_batch_layout.svh','rtl/qc_link_layout.svh',
                      'rtl/qc_link_banks.mem','rtl/qc_link_slots.mem',XDC,tcl,'tools/wp2_qc_batch_impl.py']
    if 'rtl/qc_state38.sv' in simulated['inputs_sha256']:
        files.append('rtl/qc_state38.sv')
    work = stage(name, files)
    for filename in (f for f in files if f.startswith('rtl/')):
        source = ROOT/'build'/simulation/filename
        if digest(source) != simulated['inputs_sha256'][filename]:
            raise ValueError('Changed XSim source '+filename)
        shutil.copyfile(source,work/filename)
    for filename in WORD_RTL+['rtl/qc_link_layout.svh', XDC]:
        if digest(work/filename) != receipt['inputs_sha256'][filename]:
            raise ValueError('Word checkpoint and batch implementation differ at '+filename)
    native_word = ROOT/'build'/unit/'storage.dcp'
    if digest(native_word) != receipt['evidence_sha256']['storage.dcp']:
        raise ValueError('Word checkpoint mismatch')
    shutil.copyfile(native_word, work/'word.dcp')
    source = (work/'rtl/qc_batch_word.sv').read_text()
    start = source.index('module neon_qc_batch_word')
    stub = 'rtl/qc_batch_partition.sv'
    (work/stub).write_bytes(('(* black_box *) '+source[start:source.index(');',start)+2]+'\nendmodule\n').encode())
    error = None
    try:
        command=['-mode','batch','-nolog','-nojournal','-source',tcl]
        if strided or state38 or resource_gate:
            command+=['-tclargs','strided' if strided else 'adjacent',str(int(state38)),str(int(resource_gate))]
        run_tool(DEFAULT_BIN, 'vivado', command, work, 'native.txt')
    except RuntimeError as exc:
        error = str(exc)
    reports = ['bank-shell.rpt','linked-utilization.rpt','linked-hierarchy.rpt','linked.dcp',
               'optimized-utilization.rpt','pblock-demand.rpt','resource-gate.txt','utilization.rpt','route.rpt','timing.rpt','unit.dcp','native.txt']
    present = [f for f in reports if (work/f).is_file()]
    measurements = {p:utilization(work/p) for p in ('bank-shell.rpt','linked-utilization.rpt',
                    'optimized-utilization.rpt','utilization.rpt') if p in present}
    result = dict(source='Vivado 2019.1 hierarchical SLR3 implementation of the 33x8 update engine',
                  check_lanes=264, linked_without_black_boxes='linked-utilization.rpt' in present,
                  routed='route.rpt' in present, clock_ns=3.2, measured=measurements, tool_error=error,
                  word_checkpoint_sha256=digest(work/'word.dcp'), bank_plan=variant,stored_state_bits=38 if state38 else 40,
                  stopped_at_resource_gate='resource-gate.txt' in present,application_port_measured=False,
                  excludes='raw-codeword admission, stopping logic, hard decisions, BCH, CRC and application port')
    publish(name, work, files+[stub], present, result)
    if error:
        raise RuntimeError(error)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--strided',action='store_true')
    parser.add_argument('--state38',action='store_true')
    parser.add_argument('--bank-plan',choices=('original','grouped','near','ordered'),default='original')
    parser.add_argument('--resource-gate',action='store_true',help='stop before placement when the optimized compute core alone exceeds the entire WP2 LUT limit')
    args=parser.parse_args();main(args.strided,args.bank_plan,args.state38,args.resource_gate)

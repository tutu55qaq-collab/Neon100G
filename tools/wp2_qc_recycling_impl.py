"""Implement the entire cyclic feedback circuit from the frozen independent-word XSim RTL."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import shutil

from common import DEFAULT_BIN, ROOT, digest, run_synthesis, run_tool, stage
from ooc import read_metrics
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization
from wp2_qc_recycling_inner import RTL, TOP


TCL = 'vivado/qc_recycling_impl.tcl'
TRIPLET = re.compile(r'^    wire \[521:0\] operands(\d+);$', re.M)
READ_SOURCE = re.compile(r'previous\[\d+\]|\brd_\d+_\d+\b')
WRITE_SOURCE = re.compile(r'updated\[\d+\+:18\]|\bwr_\d+_\d+\b')


def split_bus(body, pattern, name):
    signals = list(dict.fromkeys(pattern.findall(body)))
    index = {v: j for j, v in enumerate(signals)}
    if not signals:
        raise ValueError('Empty partition data bus: '+name)
    text = pattern.sub(lambda m: f'{name}[{18*index[m[0]]}+:18]', body)
    return text, signals


def cat(values):
    # The first signal in the mapping is the low field of the packed bus.
    return '{'+','.join(reversed(values))+'}'


def partition(work):
    source = (work/TOP).read_text()
    if 'input wire [266:0] issue,first' not in source:
        raise ValueError('Physical build requires independent word lifetimes')
    # Keep exact native flops, mux equations, RAM parameters, port identities
    # and original bit indices. Only group them at registered data boundaries.
    start = source.index('    assign incoming[0]=')
    addr = re.search(r'^    wire \[1[01]:0\] a\d+;', source[start:], re.M).start()+start
    unit = TRIPLET.search(source).start()
    header = source[:start]
    selects = dict((int(i), expr) for i, expr in re.findall(r'    assign incoming\[(\d+)\]=(.*);', source[start:addr]))
    if set(selects) != set(range(2530)):
        raise ValueError('Incomplete physical posterior writes')
    banks, block = [], []
    for line in source[addr:unit].splitlines(keepends=True):
        if re.match(r'^    wire \[(35|71):0\] u\d+;',line) and block:
            banks.append(''.join(block)); block = []
        block.append(line)
        if re.search(r' bram\d+\(clk,run,', line):
            banks.append(''.join(block)); block = []
    if block:
        banks.append(''.join(block))
    independent = re.findall(r' bram(\d+)\(clk,run,',source[addr:unit])
    shared = re.findall(r' u_bank(\d+)\(clk,run,',source[addr:unit])
    if (list(map(int,independent))!=list(range(len(independent))) or list(map(int,shared))!=list(range(len(shared))) or
            len(banks)!=len(independent)+len(shared) or len(shared)<123):
        raise ValueError('Incomplete set of instantiated physical posterior banks')
    modules, instances, stubs = [], [], []
    table = header[header.index('    function automatic at_phase'):header.index('endfunction')+len('endfunction')]+'\n'

    def emit(name, ports, pins, body):
        filename = 'rtl/'+name+'.sv'
        interface = 'module '+name+'('+',\n    '.join(ports)+');\n'
        (work/filename).write_bytes((interface+body+'endmodule\n').encode())
        modules.append(name)
        instances.append('    '+name+' part_'+name+'('+','.join(pins)+');')
        stubs.append('(* black_box *) '+interface+'endmodule\n')

    covered = []
    for base in range(0,len(banks),48):
        body = ''.join(banks[base:base+48])
        ids = list(dict.fromkeys(int(v) for v in re.findall(r'previous\[(\d+)\]',body)))
        write_ids = set(map(int,re.findall(r'incoming\[(\d+)\]',body)))
        if set(ids)!=write_ids:
            raise ValueError('Mismatch between bank write and read fields')
        covered.extend(ids)
        equations = ''.join(f'    wire [17:0] in{i}={selects[i]};\n' for i in ids)
        equations, origin = split_bus(equations,WRITE_SOURCE,'from_checks')
        body = re.sub(r'incoming\[(\d+)\]',lambda m:'in'+m[1],body)
        index = {v:j for j,v in enumerate(ids)}
        body = re.sub(r'previous\[(\d+)\]',lambda m:f'to_checks[{18*index[int(m[1])]}+:18]',body)
        name = f'cyclic_memory_{base//48}'
        ports = ['input wire clk,rst,advance,run','input wire [6:0] phase,write_phase','input wire [10:0] future_cursor',
                 f'input wire [{18*len(origin)-1}:0] from_checks',f'output wire [{18*len(ids)-1}:0] to_checks']
        pins = ['clk','rst','advance','run','phase','write_phase','future_cursor',cat(origin),cat([f'previous[{i}]' for i in ids])]
        emit(name,ports,pins,table+equations+body)
    if sorted(covered)!=list(range(2530)):
        raise ValueError('Duplicated or missing physical posterior port')

    slices = list(TRIPLET.finditer(source))
    if [int(m[1]) for m in slices]!=list(range(89)):
        raise ValueError('Incomplete permanent and helper compute units')
    for lo in range(0,89,3):
        hi = min(lo+3,89)
        body = source[slices[lo].start():slices[hi].start() if hi<89 else source.rindex('endmodule')]
        body, values = split_bus(body,READ_SOURCE,'from_memory')
        ports = ['input wire clk,rst','input wire [6:0] read_phase']
        pins = ['clk','rst','read_phase']
        for direction, signal, size in [('input','valid_q',3),('input','first_q',3),('input','channel_q',522),
                ('input','old_states',114),('output','retire',3),('output','updated',522),('output','next_states',114)]:
            limits = f'[{hi*size-1}:{lo*size}]'
            ports.append(f'{direction} wire {limits} {signal}')
            pins.append(signal+limits)
        ports.append(f'input wire [{18*len(values)-1}:0] from_memory')
        pins.append(cat(values))
        emit(f'cyclic_compute_{lo//3}',ports,pins,table+body)
    shell = 'rtl/cyclic_shell.sv'
    (work/shell).write_bytes((header+'\n'.join(instances)+'\nendmodule\n').encode())
    (work/'rtl/cyclic_stubs.sv').write_bytes(''.join(stubs).encode())
    return modules, shell


def main(snapshot,mode,cache):
    snapshot = Path(snapshot)
    paired_rtl = 'rtl/qc_recycling_pair_ram.sv'
    paired = (snapshot/paired_rtl).is_file()
    name = 'wp2-qc-recycling-inner-'+('paired-' if paired else '')+'partitioned-'+mode
    bench = 'sim/tb_qc_recycling_inner.sv'
    files = ['tools/wp2_qc_recycling_impl.py',TCL,'vivado/internal-clock.xdc']
    work = stage(name,files)
    native_rtl = RTL+([paired_rtl] if paired else [])
    for path in [*native_rtl,TOP,bench]:
        (work/path).parent.mkdir(exist_ok=True)
        shutil.copyfile(snapshot/path,work/path)
        files.append(path)
    modules,shell = partition(work)
    units = ['rtl/'+m+'.sv' for m in modules]
    files += units+[shell,'rtl/cyclic_stubs.sv']
    (work/'parts.txt').write_bytes(('\n'.join(modules)+'\n').encode())
    files.append('parts.txt')
    if mode in ('compile','xsim'):
        glbl = DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
        run_tool(DEFAULT_BIN,'xvlog',['--sv',*native_rtl,*units,shell,bench,str(glbl)],work,'compile.txt')
        if mode=='compile':
            print(f'Compiled all {len(modules)} native partitions'); return
        if not (snapshot/'events.hex').exists():
            raise ValueError('Missing source input and independently computed output vectors')
        shutil.copyfile(snapshot/'events.hex',work/'events.hex')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps',
                 'tb_qc_recycling_independent','glbl','-s','physical'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['physical','-R'],work,'sim.txt')
        if 'NEON_CYCLIC_INNER_PASS checks=155904 edges=4462080' not in (work/'sim.txt').read_text(errors='replace'):
            raise ValueError((work/'sim.txt').read_text(errors='replace')[-1200:])
        publish(name,work,files,['elab.txt','compile.txt','sim.txt','events.hex'],
                dict(source='Vivado 2019.1 native partitioned complete posterior feedback XSim',
                     scalar_checks=155904,checked_edge_updates=4462080,incorrect=0,
                     fixture_sha256=digest(work/'events.hex'),application_port_measured=False))
        return
    if cache:
        cache = Path(cache)
        for f in files:
            if digest(work/f)!=digest(cache/f):
                raise ValueError('Cannot reuse DCP from different source '+f)
        for m in modules:
            if (cache/(m+'.dcp')).is_file() and (cache/(m+'.rpt')).is_file():
                for suffix in ('.rpt','.dcp'):
                    shutil.copyfile(cache/(m+suffix),work/(m+suffix))
    retries = run_synthesis(work,TCL,[])
    logs = [m+'.rpt' for m in modules]+['native.txt','linked.rpt','optimized-utilization.rpt','hierarchy.rpt','inner.dcp','decision.txt']
    metrics = utilization(work/'optimized-utilization.rpt')
    decision = (work/'decision.txt').read_text().strip()
    record = dict(source='Vivado 2019.1 linked complete 267-lane inner RTL, including dynamic physical addresses, muxes, check states and posterior feedback',
                  partition_count=len(modules),resolved_all_physical_partitions=True,shared_with_flat_xsim_sha256=digest(work/TOP),
                  layout=metrics,physical_clock_ns=3.2,decision=decision,routed=decision=='routed',application_port_measured=False,
                  excludes='received-channel admission memory, stop and ordered hard-decision output, front FIFO, BCH, CRC and application interface')
    if decision=='routed':
        record.update(routed_metrics=read_metrics(work),internal_slack=(work/'internal-paths.txt').read_text().splitlines())
        logs += ['unit.dcp','timing.rpt','utilization.rpt','route.rpt','drc.rpt','internal-paths.txt']
    publish(name,work,files,logs+retries,record)


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('compile','xsim','ooc'))
    parser.add_argument('snapshot',help='frozen independent-word run containing the generated original RTL')
    parser.add_argument('--cache',help='resume completed physical partitions of an identical build')
    args = parser.parse_args()
    main(args.snapshot,args.mode,args.cache)

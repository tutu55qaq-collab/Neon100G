"""Implement the entire cyclic feedback circuit from the frozen independent-word XSim RTL."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

from common import DEFAULT_BIN, ROOT, digest, run_synthesis, run_tool, stage
from ooc import read_metrics
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization
from wp2_qc_recycling_inner import RTL, TOP


TCL = 'vivado/qc_recycling_impl.tcl'
TRIPLET = re.compile(r'^    wire \[521:0\] operands(\d+);$', re.M)
READ_SOURCE = re.compile(r'previous\[\d+\]|\brd_\d+_\d+\b')
WRITE_SOURCE = re.compile(r'updated\[\d+\+:18\]|\bwr_\d+_\d+\b')


def definitions(folder,files):
    inventory={}
    for f in files:
        for m in re.finditer(r'^\s*module\s+(\w+)\b[\s\S]*?\bendmodule\b',(folder/f).read_text(),re.M):
            if m[1] in inventory: raise ValueError('Duplicate module '+m[1])
            inventory[m[1]]=m[0].strip()
    return inventory


def closure(inventory,top):
    reachable={};pending=[top]
    while pending:
        module=pending.pop()
        if module in reachable: continue
        body=inventory[module]
        reachable[module]=body
        pending.extend(name for name in set(re.findall(r'\b[A-Za-z_]\w*\b',body)) if name in inventory and name not in reachable)
    return reachable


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


def dual_selects(body):
    # Transform only exact two-input muxes. Larger phase trees remain
    # available to the native LUT6/MUXF7 mapper.
    writes=r"    wire \[17:0\] (in\d+)=\((at_phase\(84'h[0-9a-f]+,write_phase\))\?(from_checks\[\d+\+:18\]):(from_checks\[\d+\+:18\])\);"
    def write(m):
        dest,select,b,a=m.groups()
        return f'    wire [17:0] {dest};neon_qc_dual_select mux_{dest}({select},{a},{b},{dest});'
    body=re.sub(writes,write,body)
    reads=r"    assign (operands\d+)\[(\d+)\+:18\]=\(channel_q\[(\d+)\+:18\]&(mask\d+)\)\|\(\(from_memory\[(\d+)\+:18\]\)&~\4\);"
    def read(m):
        dest,offset,channel,mask,source=m.groups()
        return '\n'.join(f'    neon_qc_dual_select #(.WIDTH(6)) mux_{mask}_{j}({mask}[{j}],from_memory[{int(source)+j}+:6],channel_q[{int(channel)+j}+:6],{dest}[{int(offset)+j}+:6]);' for j in (0,6,12))
    return re.sub(reads,read,body)


def partition(work,packed=False):
    source = (work/TOP).read_text()
    if 'input wire [266:0] issue,first' not in source:
        raise ValueError('Physical build requires independent word lifetimes')
    # Keep exact native flops, mux equations, RAM parameters, port identities
    # and original bit indices. Only group them at registered data boundaries.
    start = source.index('    assign incoming[0]=')
    first_select=re.search(r'^    wire \[17:0\] selected\d+;neon_qc267_carry_select',source,re.M)
    if first_select: start=min(start,first_select.start())
    addr = re.search(r'^    wire \[\d+:0\] a\d+;', source[start:], re.M).start()+start
    unit = TRIPLET.search(source).start()
    header = source[:start]
    selects = dict((int(i), expr) for i, expr in re.findall(r'    assign incoming\[(\d+)\]=(.*);', source[start:addr]))
    selected_routes={int(i):line for line,i in re.findall(r'^(    wire \[17:0\] selected(\d+);neon_qc267_carry_select .*?;)$',source[start:addr],re.M)}
    if set(selected_routes)!={i for i,expr in selects.items() if expr==f'selected{i}'}:
        raise ValueError('Missing a selected write path')
    port_count=int(re.search(r'previous\[0:(\d+)\]',header)[1])+1
    if port_count not in (2530,2548) or set(selects) != set(range(port_count)):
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
        if packed: body=dual_selects(body)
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
        equations = ''.join(selected_routes[i]+'\n' for i in ids if i in selected_routes)
        equations += ''.join(f'    wire [17:0] in{i}={selects[i]};\n' for i in ids)
        equations, origin = split_bus(equations,WRITE_SOURCE,'from_checks')
        body = re.sub(r'incoming\[(\d+)\]',lambda m:'in'+m[1],body)
        index = {v:j for j,v in enumerate(ids)}
        body = re.sub(r'previous\[(\d+)\]',lambda m:f'to_checks[{18*index[int(m[1])]}+:18]',body)
        name = f'cyclic_memory_{base//48}'
        ports = ['input wire clk,rst,advance,run','input wire [6:0] phase,write_phase','input wire [10:0] future_cursor',
                 f'input wire [{18*len(origin)-1}:0] from_checks',f'output wire [{18*len(ids)-1}:0] to_checks']
        pins = ['clk','rst','advance','run','phase','write_phase','future_cursor',cat(origin),cat([f'previous[{i}]' for i in ids])]
        emit(name,ports,pins,table+equations+body)
    if sorted(covered)!=list(range(port_count)):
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


def recover_partitions(generated,previous,files,modules):
    driver='tools/wp2_qc_recycling_impl.py'
    for f in files:
        if f!=driver and digest(generated/f)!=digest(previous/f):
            raise ValueError('Cannot resume changed partition inputs: '+f)
    evidence={}
    for m in modules:
        dcp=previous/(m+'.dcp')
        if not dcp.is_file(): continue
        with ZipFile(dcp) as archive:
            if archive.testzip() is not None: raise ValueError('Incomplete partition: '+m)
        evidence[m]=dict(checkpoint_sha256=digest(dcp),report_sha256=digest(previous/(m+'.rpt')))
    number=1
    while (previous/f'native-before-resume-{number}.txt').exists(): number+=1
    shutil.copyfile(previous/'native.txt',previous/f'native-before-resume-{number}.txt')
    shutil.copyfile(generated/driver,previous/driver)
    print(f'Resuming {len(evidence)} verified checkpoints out of {len(modules)} in {previous}',flush=True)
    return evidence


def synthesize_partitions(work,modules,checkpoint_only=False):
    # On Windows, 2019.1 can append a slash to its RTD temporary path
    # after each in-memory project. A fresh invocation resets the path.
    logs=[]
    while True:
        before=sum((work/(m+'.dcp')).is_file() for m in modules)
        try:
            return logs+run_synthesis(work,TCL,['--checkpoint-only'] if checkpoint_only else [])
        except RuntimeError:
            failed=work/'native.txt'
            body=failed.read_text(errors='replace')
            after=sum((work/(m+'.dcp')).is_file() for m in modules)
            if after<=before or '[Synth 8-787]' not in body or 'realtime/tmp//' not in body:
                raise
            log=f'native-rtd-after-{after}-parts.txt'
            shutil.copyfile(failed,work/log)
            logs.append(log)
            print(f'Vivado RTD path failed after {after} complete partitions. Continuing with a fresh process.',flush=True)


def main(snapshot,mode,cache,sample=None,compatible=(),packed=False,resume=None):
    snapshot = Path(snapshot)
    paired_rtl = 'rtl/qc_recycling_pair_ram.sv'
    paired = (snapshot/paired_rtl).is_file()
    wide_rtl='rtl/qc_recycling_wide_ram.sv'
    local_memory=(snapshot/wide_rtl).is_file()
    visit=re.search(r'neon_qc_recycling_check_state #\(\.REVISIT\((\d+)\)',(snapshot/TOP).read_text())
    variant=f'layer{int(visit[1])//84}-' if visit else ''
    variant_plans=list((snapshot/'results').glob('wp2-qc-recycling-layer*-delay*-fabric.json'))
    if len(variant_plans)>1: raise ValueError('Ambiguous physical allocation in the selected snapshot')
    if variant_plans:
        max_delay=json.loads(variant_plans[0].read_bytes())['maximum_pair_retiming_per_side']
        variant+=f'delay{max_delay}-'
    if 'previous[0:2547]' in (snapshot/TOP).read_text(): variant+='pinned-'
    joint=(snapshot/'rtl/qc267_joint_orbit.sv').is_file()
    if joint: variant+='joint-'
    carry=(snapshot/'rtl/qc267_min_merge.sv').is_file()
    if carry: variant+='carry-'
    if 'localparam P=8-W;' in (snapshot/'rtl/qc_min_sum_lane.sv').read_text(): variant+='tapped-'
    if ')) route_write' in (snapshot/TOP).read_text(): variant+='routes-'
    if packed: variant+='dual-'
    name = 'wp2-qc-recycling-inner-'+variant+('local-' if local_memory else '')+('paired-' if paired else '')+'partitioned-'+mode
    if sample is not None: name+='-'+sample
    bench = 'sim/tb_qc_recycling_inner.sv'
    files = ['tools/wp2_qc_recycling_impl.py',TCL,'vivado/internal-clock.xdc']
    work = stage(('qc267-route-'+(sample or mode)) if 'routes-' in variant else name,files)
    native_rtl = RTL+([paired_rtl] if paired else [])+([wide_rtl] if local_memory else [])
    if joint: native_rtl+=['rtl/qc267_joint_orbit.sv']
    if carry: native_rtl+=['rtl/qc267_min_merge.sv']
    for path in [*native_rtl,TOP,bench]:
        (work/path).parent.mkdir(exist_ok=True)
        shutil.copyfile(snapshot/path,work/path)
        files.append(path)
    if packed and 'module neon_qc_dual_select' not in (work/'rtl/qc_recycling_checks.sv').read_text():
        # A frozen flat reference predating the explicit mapper may lack
        # its primitive wrapper. Append only that separately hashed module.
        module=definitions(ROOT,['rtl/qc_recycling_checks.sv'])['neon_qc_dual_select']
        with (work/'rtl/qc_recycling_checks.sv').open('a',encoding='ascii') as f: f.write('\n'+module+'\n')
    modules,shell = partition(work,packed)
    units = ['rtl/'+m+'.sv' for m in modules]
    files += units+[shell,'rtl/cyclic_stubs.sv']
    (work/'parts.txt').write_bytes(('\n'.join(modules)+'\n').encode())
    files.append('parts.txt')
    (work/'memory-count.txt').write_bytes((str(sum(m.startswith('cyclic_memory_') for m in modules))+'\n').encode())
    files.append('memory-count.txt')
    if sample is not None:
        if sample not in modules or mode!='synth': raise ValueError('Select one generated physical partition for sample synthesis')
        retries=run_synthesis(work,TCL,[sample])
        record=dict(source='Vivado 2019.1 synthesis of one exact hierarchical partition of the cyclic feedback circuit',
                partition=sample,layout=utilization(work/(sample+'.rpt')),parent_rtl_sha256=digest(work/TOP),
                application_port_measured=False,complete_receiver=False)
        if packed: record['dual_select_instances']=(work/('rtl/'+sample+'.sv')).read_text().count('neon_qc_dual_select')
        publish(name,work,files,[sample+'.rpt',sample+'.dcp','native.txt']+retries,record)
        return
    if mode=='synth': raise ValueError('For sample synthesis select a physical partition')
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
    evidence={}
    if compatible:
        # A row of bank addresses can change without changing any of the
        # arithmetic partitions. Reuse a DCP only when its exact transitive
        # Verilog module bodies, clock constraint, part, mode and synthesis
        # command match. A completed .dcp is renamed atomically by Tcl.
        design=definitions(work,[*native_rtl,*units])
        for source in map(Path,compatible):
            if digest(source/'vivado/internal-clock.xdc')!=digest(work/'vivado/internal-clock.xdc'): continue
            script=(source/TCL).read_text();actual_script=(work/TCL).read_text()
            for setting in ('set part xcvu13p-flga2577-2-i','[version -short] ne "2019.1"',
                            'synth_design -part $part -mode out_of_context -top $m'):
                if setting not in script or setting not in actual_script: raise ValueError('Incompatible partition synthesis command')
            step=r'create_project -in_memory -part \$part\s+read_verilog -sv \$deps[\s\S]*?close_project'
            if re.search(step,script)[0]!=re.search(step,actual_script)[0]: raise ValueError('Changed partition synthesis sequence')
            src_files=[f'rtl/{f.name}' for f in (source/'rtl').glob('*.sv')
                       if f.stem in modules or (f.stem.startswith('qc_') and f.stem!='qc_recycling_inner') or f.stem in ('qc267_joint_orbit','qc267_min_merge')]
            prior=definitions(source,src_files)
            for m in modules:
                checkpoint=source/(m+'.dcp')
                if (work/(m+'.dcp')).is_file() or not checkpoint.is_file() or not (source/(m+'.rpt')).is_file(): continue
                if m not in prior or closure(prior,m)!=closure(design,m): continue
                for suffix in ('.rpt','.dcp'): shutil.copyfile(source/(m+suffix),work/(m+suffix))
                evidence[m]=dict(checkpoint_sha256=digest(checkpoint),report_sha256=digest(source/(m+'.rpt')))
    if resume:
        previous=Path(resume)
        evidence=recover_partitions(work,previous,files,modules)
        work=previous
    retries = synthesize_partitions(work,modules)
    logs = [m+'.rpt' for m in modules]+['native.txt','linked.rpt','optimized-utilization.rpt','hierarchy.rpt','inner.dcp','decision.txt']
    if resume: logs.extend(sorted(p.name for p in work.glob('native-before-resume-*.txt')))
    metrics = utilization(work/'optimized-utilization.rpt')
    decision = (work/'decision.txt').read_text().strip()
    record = dict(source='Vivado 2019.1 linked complete 267-lane inner RTL, including dynamic physical addresses, muxes, check states and posterior feedback',
                  partition_count=len(modules),resolved_all_physical_partitions=True,shared_with_flat_xsim_sha256=digest(work/TOP),
                  layout=metrics,physical_clock_ns=3.2,decision=decision,routed=decision=='routed',application_port_measured=False,
                  excludes='received-channel admission memory, stop and ordered hard-decision output, front FIFO, BCH, CRC and application interface')
    if compatible or resume: record['reused_native_partitions']=evidence
    if packed:
        record['flat_reference_sha256']=record.pop('shared_with_flat_xsim_sha256')
        record['explicit_dual_selects']=True
    if decision=='routed':
        record.update(routed_metrics=read_metrics(work),internal_slack=(work/'internal-paths.txt').read_text().splitlines())
        logs += ['unit.dcp','timing.rpt','utilization.rpt','route.rpt','drc.rpt','internal-paths.txt']
    publish(name,work,files,logs+retries,record)


if __name__=='__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('compile','xsim','ooc','synth'))
    parser.add_argument('snapshot',help='frozen independent-word run containing the generated original RTL')
    parser.add_argument('--cache',help='resume completed physical partitions of an identical build')
    parser.add_argument('--resume',type=Path,help='continue a failed native OOC in its existing directory after checking all source and checkpoint hashes')
    parser.add_argument('--sample',help='synthesize a named physical partition with its real connections')
    parser.add_argument('--compatible',action='append',default=[],help='reuse only identical transitive module definitions from this native partition directory')
    parser.add_argument('--dual-selects',action='store_true',help='map eligible adjacent pairs of 2:1 muxes into a single LUT6_2')
    args = parser.parse_args()
    if args.resume and (args.mode!='ooc' or args.cache or args.sample or args.compatible):
        parser.error('--resume requires a complete OOC run without other partition caches')
    main(args.snapshot,args.mode,args.cache,args.sample,args.compatible,args.dual_selects,args.resume)

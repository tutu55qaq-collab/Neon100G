"""Resolve all physical modules of the exact received-data XSim production design."""
import json
from pathlib import Path
import shutil
import time
from zipfile import ZipFile,BadZipFile

from common import digest, run_synthesis
from ooc import read_metrics
from wp2_hardware import publish
from wp2_qc267_full import BACK, CORE, DESIGN, GENERATED, GENERATOR, TOP
from wp2_qc_batch_impl import utilization
from wp2_qc_recycling_impl import definitions, closure


TCL='vivado/qc267_full.tcl'
PARTS={
    'neon_qc267_first_use':['rtl/qc267_control.sv','rtl/qc267_first_bank.sv',GENERATED[1]],
    'neon_qc267_final_signs':['rtl/qc267_control.sv','rtl/qc267_sign_column.sv','rtl/qc267_syndrome.sv',
        'rtl/qc_outer_probe.sv','rtl/qc267_verdict.sv',GENERATED[2]],
    'neon_qc267_retirement':['rtl/qc267_retirement.sv'],
    'neon_qc_parallel_payload':[f for f in BACK if f.endswith('.sv')],
}


def implement(work,identity,inner):
    if inner is None or not inner.is_dir(): raise ValueError('Specify the native pinned 12-visit inner directory')
    core_files=[*CORE,'rtl/qc_recycling_pair_ram.sv','rtl/qc_recycling_wide_ram.sv',TOP]
    production=closure(definitions(work,core_files),'neon_qc_recycling_inner')
    frozen=closure(definitions(inner,core_files),'neon_qc_recycling_inner')
    if digest(work/TOP)!=digest(inner/TOP) or production!=frozen:
        raise ValueError('Different reachable physical inner design')
    unused_source_differences=[f for f in core_files if digest(work/f)!=digest(inner/f)]
    stubs=[]
    for module, src in [
        ('neon_qc_recycling_inner',TOP),('neon_qc267_first_use',GENERATED[1]),('neon_qc267_final_signs',GENERATED[2]),
        ('neon_qc267_retirement','rtl/qc267_retirement.sv'),('neon_qc_parallel_payload','rtl/qc_parallel_payload.sv')]:
        body=(work/src).read_text()
        start=body.index('module '+module+'(') if 'module '+module+'(' in body else body.index('module '+module+' #')
        stubs.append('(* black_box *) '+body[start:body.index(');',start)+2]+'\nendmodule\n')
    (work/'rtl/qc267_stubs.sv').write_text(''.join(stubs))
    for name,paths in {**PARTS,'receiver':['rtl/qc267_stubs.sv','rtl/qc267_control.sv','rtl/qc_cyclic_admission.sv',
                                        'rtl/qc_pair_buffer.sv','rtl/qc267_receiver.sv']}.items():
        (work/(name+'.sources')).write_text('\n'.join(paths)+'\n')
    run_synthesis(work,TCL,['parts'])
    shutil.copyfile(work/'native.txt',work/'native-parts.txt')
    print('Receiver wrapper and all four peripherals synthesized. Waiting for matching frozen inner checkpoint.',flush=True)
    original=inner/'inner.dcp'
    while True:
        try:
            with ZipFile(original) as checkpoint:
                if checkpoint.testzip() is None: break
        except (FileNotFoundError,BadZipFile,PermissionError): pass
        time.sleep(10)
    shutil.copyfile(original,work/'frozen-inner.dcp')
    checkpoint_sha=digest(original)
    if digest(work/'frozen-inner.dcp')!=checkpoint_sha: raise ValueError('Changed checkpoint while copying')
    error=None
    try:
        run_synthesis(work,TCL,['link'])
    except RuntimeError as exc:
        error=str(exc)
    files=DESIGN+GENERATED+GENERATOR+[TCL,'vivado/internal-clock.xdc','tools/wp2_qc267_impl.py']
    possible=['native-parts.txt','native.txt','production.json','linked-utilization.rpt','linked-hierarchy.rpt',
              'optimized-utilization.rpt','hierarchy.rpt','decision.txt','pblock-demand.rpt','internal-paths.txt',
              'internal-setup.rpt','internal-hold.rpt','route.rpt','timing.rpt','drc.rpt','utilization.rpt',
              'linked-receiver.dcp','routed-receiver.dcp']+[m+'.rpt' for m in PARTS]
    logs=[f for f in possible if (work/f).is_file()]
    status=(work/'decision.txt').read_text().strip() if (work/'decision.txt').is_file() else 'native_error'
    record=dict(source='Vivado 2019.1 complete linked 267-lane QC+BCH production receiver, including real stop and ordered payload',
        production_sha256=identity,inner_checkpoint_sha256=checkpoint_sha,part='xcvu13p-flga2577-2-i',
        clock_ns=3.2,decision=status,route_gate=False,tool_error=error,
        matched_reachable_inner_modules=sorted(production),files_with_only_unreferenced_differences=unused_source_differences,
        utilization={p:utilization(work/p) for p in ('linked-utilization.rpt','optimized-utilization.rpt') if p in logs})
    if status=='routed':
        phys=read_metrics(work)
        slack=dict(line.split() for line in (work/'internal-paths.txt').read_text().splitlines())
        record.update(routed=phys,internal_slack_ns=slack,route_gate=(phys['lut']<=265000 and phys['dsp']==0 and
            phys['uram']<=292 and phys['bram36_equivalent']<=600 and phys['routable_nets']==phys['routed_nets'] and
            phys['route_errors']==0 and float(slack['setup'])>=.100 and float(slack['hold'])>=.020))
    publish('wp2-qc267-full-ooc',work,files,logs,record)
    if error: raise RuntimeError(error)

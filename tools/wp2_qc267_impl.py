"""Resolve all physical modules of the exact received-data XSim production design."""
import json
import os
from pathlib import Path
import re
import shutil
import time
from zipfile import ZipFile,BadZipFile

from common import ROOT,digest,run_synthesis
from ooc import read_metrics
from wp2_qc267_full import BACK, CORE, GENERATED, TOP,build_inputs,publish_receiver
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


def peripheral_partition(receiver,top):
    from common import stage
    from wp2_hardware import publish
    supported=('neon_qc267_hard_terminal','neon_qc267_local_probe','neon_qc267_natural_payload')
    if top not in supported: raise ValueError('Choose a terminal, probe, or payload partition')
    manifest=json.loads((receiver/'production.json').read_bytes())
    if 'rtl/qc267_quad_stop.sv' not in manifest['files']: raise ValueError('Expected the dual-SLR sign-export receiver')
    files=[TCL,'tools/wp2_qc267_impl.py'];name='wp2-qc267-part-'+top.removeprefix('neon_qc267_').replace('_','-')+'-synth'
    work=stage(name,files)
    paths=(receiver/(top+'.sources')).read_text().splitlines()
    for p in [*paths,*(s for s in manifest['files'] if s.endswith(('.svh','.mem')))]:
        if digest(receiver/p)!=manifest['files'][p]: raise ValueError('Candidate RTL changed: '+p)
        (work/p).parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(receiver/p,work/p);files.append(p)
    for p in (top+'.sources','vivado/internal-clock.xdc','production.json'):
        shutil.copyfile(receiver/p,work/p);files.append(p)
    # Used by the Tcl dispatcher to identify the top list for this source.
    for p in ('rtl/qc267_hard_terminal.sv','rtl/qc267_quad_stop.sv'):
        if p not in files:
            shutil.copyfile(receiver/p,work/p);files.append(p)
    native_mode=['one',top]
    method='Vivado 2019.1 production OOC peripheral synthesis'
    origin={}
    previous=ROOT/'results/wp2-qc267-natural-payload-offset-pipe-ooc.json'
    if top=='neon_qc267_natural_payload' and previous.is_file():
        receipt=json.loads(previous.read_bytes())
        rtl={p:h for p,h in receipt['inputs_sha256'].items() if p.startswith('rtl/')}
        if (all(manifest['files'].get(p)==h for p,h in rtl.items()) and set(paths)<=rtl.keys() and
                digest(receiver/'vivado/internal-clock.xdc')==receipt['inputs_sha256']['vivado/internal-clock.xdc']):
            source=ROOT/'build'/previous.stem/'natural.dcp'
            shutil.copyfile(source,work/'routed-backend.dcp')
            h=digest(work/'routed-backend.dcp')
            if h!=receipt['evidence_sha256']['natural.dcp']: raise ValueError('Changed routed backend checkpoint')
            native_mode=['unplace_backend']
            method='Vivado 2019.1 logical checkpoint extracted from the identical SLR2 routed BCH; placement and routing cleared'
            name=name.removesuffix('-synth')+'-reused'
            origin=dict(routed_component_sha256=h,source_receipt=previous.name)
    logs=run_synthesis(work,TCL,native_mode)+['native.txt',top+'.rpt',top+'.dcp']
    current=(receiver/'native.txt').read_text(errors='replace')
    started=re.search(r'^Command: synth_design [^\n]*-top '+re.escape(top)+r'\b',current,re.M)
    installed=False
    if not started and not (receiver/(top+'.rpt')).exists() and not (receiver/(top+'.dcp')).exists():
        # The sequential dispatcher skips only complete DCPs. Expose the
        # closed report first and never replace a concurrently finished file.
        try:
            os.link(work/(top+'.rpt'),receiver/(top+'.rpt'))
            os.link(work/(top+'.dcp'),receiver/(top+'.dcp'))
            installed=True
        except FileExistsError:
            pass
    publish(name,work,files,logs,dict(source=method,**origin,
        production_sha256=manifest['rtl_sha256'],module=top,resources=utilization(work/(top+'.rpt')),
        installed_in_waiting_receiver=installed))


def routed_measurements(work,split):
    physical=read_metrics(work,(2,3) if split else (3,))
    regions=physical['physical_counts_slr0_to_slr3']
    slack={k:float(v) for k,v in (line.split() for line in (work/'internal-paths.txt').read_text().splitlines())}
    core_only=(work/'rtl/qc267_quad_stop.sv').is_file()
    limit=265000 if core_only or not split else 255000
    passed=(regions['lut'][3]<=limit and regions['uram'][3]<=292 and regions['bram36_equivalent'][3]<=600 and
            physical['dsp']==0 and physical['route_errors']==0 and physical['routable_nets']==physical['routed_nets'] and
            slack['setup']>=.100 and slack['hold']>=.020)
    result=dict(routed=physical,internal_slack_ns=slack,route_gate=passed)
    if core_only:
        if not split: raise ValueError('The production sign-export receiver spans two SLRs')
        by_path={k:float(v) for k,v in (line.split() for line in (work/'slr-paths.txt').read_text().splitlines())}
        required={f'slr{a}_to_slr{b}_{kind}':tol for a in (2,3) for b in (2,3)
                  for kind,tol in [('setup',.100),('hold',.020)]}
        if by_path.keys()!=required.keys(): raise ValueError('Missing routed internal or crossing paths')
        report=(work/'utilization.rpt').read_text(errors='replace')
        rows=re.findall(r'^\|\s*(SLR[23] (?:<->|->) SLR[23])\s*\|\s*([\d,]+)\s*\|',report,re.M)
        sll={k:int(v.replace(',','')) for k,v in rows}
        if set(sll)!={'SLR2 -> SLR3','SLR3 -> SLR2','SLR3 <-> SLR2'}: raise ValueError('Missing native SLL counts')
        packing={}
        for direction in ('SLR2 -> SLR3','SLR3 -> SLR2'):
            block=report.split('|   '+direction,1)[1].split('Using Both TX_REG and RX_REG',1)
            uses=re.search(r'^\s*\|\s*([\d,]+)',block[1])
            packing[direction]=int(uses[1].replace(',',''))
        result.update(placement_slrs=[2,3],timing_by_slr_ns=by_path,physical_sll=sll,laguna_tx_rx_pairs=packing,
                      route_gate=(passed and all(by_path[k]>=tol for k,tol in required.items()) and
                                  regions['lut'][2]<=150000 and regions['uram'][2]<=320 and regions['bram36_equivalent'][2]<=545))
    return result


def matches_peripheral(work,source,paths,top,hashes):
    # Candidate files may also contain modules for an unused front geometry.
    # Check the bytes used by the original build before comparing the two
    # complete sets of reachable module bodies. Included tables are checked
    # separately by their original hashes.
    if any(not (source/f).is_file() or digest(source/f)!=hashes.get(f) for f in paths): return False
    if all(digest(work/f)==hashes[f] for f in paths): return True
    previous=closure(definitions(source,paths),top)
    current=closure(definitions(work,paths),top)
    return previous==current


def restore_parts(work,parts,cache):
    evidence={}
    for name,paths in parts.items():
        candidates=[]
        if cache:
            old=cache/(name+'.sources')
            if old.is_file() and old.read_text().splitlines()==paths:
                previous=json.loads((cache/'production.json').read_bytes())['files']
                includes=[p for p in previous if p.endswith(('.svh','.mem'))]
                if matches_peripheral(work,cache,paths,name,previous) and all(
                        previous[p]==digest(work/p)==digest(cache/p) for p in includes):
                    candidates.append((cache,name+'.dcp',name+'.rpt',None))
        if name=='neon_qc267_first_use' and (work/'rtl/qc267_tile_ingress.sv').exists():
            generated=(work/GENERATED[1]).read_text()
            variant='tiled'
            if 'neon_qc267_fine_pack' in generated: variant='fine'
            elif 'neon_qc267_visit_rom' in generated: variant='indexed'
            elif 'write_map_q' in generated: variant='striped'
            elif 'neon_qc267_diagonal_return data' in generated: variant='diagonal'
            elif 'neon_qc267_return_rotate data' in generated: variant='mapped'
            elif 'wire [3:0] return_step' in generated: variant='folded'
            elif 'neon_qc267_helper_store #' in generated: variant='streamed'
            elif 'age_slot[0:7]' in generated: variant='scheduled'
            elif (work/'rtl/qc267_phase_ingress.sv').exists(): variant='phase'
            slots='-slots8' if ',.ADDR_BITS(9)' in generated else ''
            sample='wp2-qc267-first-use-'+variant+slots+'-synth'
            receipt=ROOT/'results'/(sample+'.json')
            if receipt.is_file():
                record=json.loads(receipt.read_bytes())
                sample_folder=ROOT/'build'/sample
                if matches_peripheral(work,sample_folder,paths,name,record['inputs_sha256']) and (
                        record['inputs_sha256'].get('vivado/internal-clock.xdc')==digest(work/'vivado/internal-clock.xdc')):
                    candidates.append((ROOT/'build'/sample,'first-use.dcp','utilization.rpt',record['evidence_sha256']))
        for source,dcp,report,hashes in candidates:
            if not all((source/f).is_file() for f in (dcp,report)): continue
            if digest(source/'vivado/internal-clock.xdc')!=digest(work/'vivado/internal-clock.xdc'): continue
            with ZipFile(source/dcp) as data:
                if data.testzip() is not None: raise ValueError('Damaged partition: '+name)
            actual={f:digest(source/f) for f in (dcp,report)}
            if hashes and any(actual[f]!=hashes.get(f) for f in actual): raise ValueError('Changed native partition: '+name)
            shutil.copyfile(source/dcp,work/(name+'.dcp'));shutil.copyfile(source/report,work/(name+'.rpt'))
            evidence[name]=dict(checkpoint_sha256=actual[dcp],report_sha256=actual[report],
                                rtl_sha256={p:digest(work/p) for p in paths})
            break
    (work/'reused-peripherals.json').write_text(json.dumps(evidence,indent=2)+'\n')


def resume_ooc(work,inner):
    manifest=json.loads((work/'production.json').read_bytes())
    for f,h in manifest['files'].items():
        if digest(work/f)!=h: raise ValueError('Frozen production file changed: '+f)
    if (work/'rtl/qc267_quad_stop.sv').is_file():
        names=['neon_qc267_'+n for n in ('first_use','ingress_pairs','hard_terminal','local_probe','natural_payload')]
        evidence={}
        for name in names:
            dcp=work/(name+'.dcp');rpt=work/(name+'.rpt')
            if not dcp.is_file(): continue
            with ZipFile(dcp) as data:
                if data.testzip() is not None or not rpt.is_file(): raise ValueError('Incomplete partition '+name)
            evidence[name]=dict(checkpoint_sha256=digest(dcp),native_report_sha256=digest(rpt))
        saved=work/'natural-resume.json'
        if saved.exists():
            old=json.loads(saved.read_bytes())
            if any(evidence.get(k)!=v for k,v in old['completed'].items()): raise ValueError('A completed partition changed')
        saved.write_text(json.dumps(dict(production_sha256=manifest['rtl_sha256'],completed=evidence),indent=2)+'\n')
        if (work/'native.txt').is_file() and not (work/'native-parts-first-attempt.txt').is_file():
            shutil.copyfile(work/'native.txt',work/'native-parts-first-attempt.txt')
        for f in (TCL,'tools/wp2_qc267_impl.py'):
            if digest(work/f)!=digest(ROOT/f):
                previous=(work/f).with_suffix('.original'+Path(f).suffix)
                if not previous.exists(): shutil.copyfile(work/f,previous)
                shutil.copyfile(ROOT/f,work/f)
        return implement(work,manifest['rtl_sha256'],inner,split=True)
    prior=work/'native-parts-first-attempt.txt'
    if not prior.exists():
        shutil.copyfile(work/'native.txt',prior)
    proof=work/'terminal-partition-proof.json'
    print('Waiting for verified terminal partitions and inner checkpoint.',flush=True)
    while not proof.is_file(): time.sleep(8)
    record=json.loads(proof.read_bytes())
    if record['production_sha256']!=manifest['rtl_sha256']: raise ValueError('Different terminal production source')
    verify_verdict_parameters(work,record)
    for suffix in ('.rpt','.dcp'):
        f='neon_qc267_final_signs'+suffix
        if digest(work/f)!=record['evidence_sha256'][f]: raise ValueError('Changed terminal artifact: '+f)
    for f in (TCL,'tools/wp2_qc267_impl.py'):
        dst=work/f
        dst.parent.mkdir(exist_ok=True)
        if dst.is_file() and not dst.with_suffix('.initial'+dst.suffix).exists():
            shutil.copyfile(dst,dst.with_suffix('.initial'+dst.suffix))
        shutil.copyfile(ROOT/f,dst)
    implement(work,manifest['rtl_sha256'],inner)


def verify_verdict_parameters(work,receipt):
    from wp2_qc267_terminal_parts import specialize_verdict
    _,expected=specialize_verdict((work/GENERATED[2]).read_text(),(work/'rtl/qc267_verdict.sv').read_text())
    if receipt['mapping'].get('verdict_parameters')!=expected:
        raise ValueError('Terminal DCP omitted production parameter specialization')


def await_terminal(work,cache,paths):
    name='neon_qc267_final_signs'
    if cache is None: raise ValueError('Choose a frozen source for the pending terminal partition')
    previous=json.loads((cache/'production.json').read_bytes())
    if not matches_peripheral(work,cache,paths,name,previous['files']):
        raise ValueError('Terminal recovery has different reachable RTL')
    proof=cache/'terminal-partition-proof.json'
    print('Awaiting the matching bounded terminal synthesis; other receiver sources are frozen.',flush=True)
    while not proof.is_file(): time.sleep(8)
    receipt=json.loads(proof.read_bytes())
    if receipt['production_sha256']!=previous['rtl_sha256']: raise ValueError('Terminal recovery identity changed')
    verify_verdict_parameters(work,receipt)
    for suffix in ('.dcp','.rpt'):
        f=name+suffix
        if digest(cache/f)!=receipt['evidence_sha256'][f]: raise ValueError('Invalid recovered terminal '+f)
    shutil.copyfile(proof,work/'terminal-partition-proof.json')


def build_inner_checkpoint(work):
    """Build the exact 54 OOC partitions when no prior native run was supplied."""
    from wp2_qc_recycling_impl import TCL as inner_tcl,synthesize_partitions
    manifest=json.loads((work/'production.json').read_bytes())['files']
    modules=[Path(p).stem for p in manifest if re.fullmatch(r'rtl/cyclic_(?:memory|compute)_\d+\.sv',p)]
    if len(modules)!=54: raise ValueError('Expected 54 frozen inner modules')
    inner=work/'inner'
    files=[*CORE,'rtl/qc267_joint_orbit.sv','rtl/qc267_min_merge.sv','rtl/qc_recycling_pair_ram.sv',
           'rtl/qc_recycling_wide_ram.sv','rtl/cyclic_stubs.sv','rtl/cyclic_shell.sv',
           *['rtl/'+m+'.sv' for m in modules],inner_tcl,'vivado/internal-clock.xdc']
    for p in files:
        (inner/p).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(work/p,inner/p)
        if p in manifest and digest(inner/p)!=manifest[p]: raise ValueError('Changed inner input '+p)
    (inner/'parts.txt').write_text('\n'.join(modules)+'\n')
    (inner/'memory-count.txt').write_text(str(sum(m.startswith('cyclic_memory_') for m in modules))+'\n')
    synthesize_partitions(inner,modules,checkpoint_only=True)
    return inner


def publish_boundaries(work):
    from wp2_hardware import publish
    manifest=json.loads((work/'production.json').read_bytes())
    record=json.loads((work/'natural-resume.json').read_bytes())
    if record['production_sha256']!=manifest['rtl_sha256'] or len(record['completed'])!=5:
        raise ValueError('Expected five installed production boundary partitions')
    rows={};logs=['production.json','natural-resume.json']
    for name,hashes in record['completed'].items():
        rpt=name+'.rpt'
        if digest(work/rpt)!=hashes['native_report_sha256'] or digest(work/(name+'.dcp'))!=hashes['checkpoint_sha256']:
            raise ValueError('Installed physical partition changed: '+name)
        rows[name]=utilization(work/rpt);logs.append(rpt)
    totals={k:sum(row[k] for row in rows.values()) for k in next(iter(rows.values()))}
    backend='neon_qc267_natural_payload'
    reused=ROOT/'results/wp2-qc267-part-natural-payload-reused.json'
    origin=None
    if reused.is_file() and json.loads(reused.read_bytes())['evidence_sha256'][backend+'.dcp']==record['completed'][backend]['checkpoint_sha256']:
        origin=reused.stem
    publish('wp2-qc267-boundary-partitions',work,[],logs,dict(
        source='Vivado 2019.1 five actual SLR2 boundary checkpoints before full-receiver linking or placement',
        production_sha256=manifest['rtl_sha256'],resources_by_partition=rows,sum_before_receiver_link=totals,
        derived_from_routed_backend=origin,includes_receiver_shell=False))


def implement(work,identity,inner,cache=None,wait_terminal=False,split=False):
    if inner is None and (work/'rtl/qc267_quad_stop.sv').exists():
        inner=build_inner_checkpoint(work)
    if inner is None or not inner.is_dir(): raise ValueError('Specify the matching native pinned inner directory')
    core_files=[*CORE,'rtl/qc_recycling_pair_ram.sv','rtl/qc_recycling_wide_ram.sv',TOP]
    if (work/'rtl/qc267_joint_orbit.sv').is_file(): core_files.append('rtl/qc267_joint_orbit.sv')
    if (work/'rtl/qc267_min_merge.sv').is_file(): core_files.append('rtl/qc267_min_merge.sv')
    natural=(work/'rtl/qc267_hard_terminal.sv').is_file()
    core_only=(work/'rtl/qc267_quad_stop.sv').is_file()
    if natural:
        names=(inner/'parts.txt').read_text().splitlines()
        if len(names)!=54 or len(set(names))!=54: raise ValueError('Expected every actual inner partition')
        core_files=[p for p in core_files if p!=TOP]+['rtl/'+m+'.sv' for m in names]+['rtl/cyclic_shell.sv']
        manifest=json.loads((work/'production.json').read_bytes())['files']
        if any(digest(inner/p)!=manifest.get(p) or digest(work/p)!=manifest.get(p) for p in core_files):
            raise ValueError('RTL used by the inner physical partitions differs from its XSim source')
    production=closure(definitions(work,core_files),'neon_qc_recycling_inner')
    frozen=closure(definitions(inner,core_files),'neon_qc_recycling_inner')
    if (not natural and digest(work/TOP)!=digest(inner/TOP)) or production!=frozen:
        raise ValueError('Different reachable physical inner design')
    unused_source_differences=[f for f in core_files if digest(work/f)!=digest(inner/f)]
    stubs=[]
    modules=[
        ('neon_qc_recycling_inner',TOP),('neon_qc267_first_use',GENERATED[1]),('neon_qc267_final_signs',GENERATED[2]),
        ('neon_qc267_retirement','rtl/qc267_retirement.sv'),('neon_qc_parallel_payload','rtl/qc_parallel_payload.sv')]
    if natural:
        modules=modules[:2]+[('neon_qc267_ingress_pairs','rtl/qc267_ingress_pairs.sv'),
                  ('neon_qc267_hard_terminal','rtl/qc267_hard_terminal.sv'),
                  ('neon_qc267_local_probe' if core_only else 'neon_qc267_probe_link','rtl/qc267_sixth_store.sv'),
                  ('neon_qc267_natural_payload','rtl/qc267_natural_payload.sv')]
    for module,src in modules:
        body=(work/src).read_text()
        start=body.index('module '+module+'(') if 'module '+module+'(' in body else body.index('module '+module+' #')
        stubs.append('(* black_box *) '+body[start:body.index(');',start)+2]+'\nendmodule\n')
    (work/'rtl/qc267_stubs.sv').write_text(''.join(stubs))
    parts=PARTS.copy()
    if not (work/'rtl/qc267_first_bank.sv').exists():
        parts['neon_qc267_first_use']=['rtl/qc267_control.sv','rtl/qc267_tile_ingress.sv',
            *(['rtl/qc267_phase_ingress.sv'] if (work/'rtl/qc267_phase_ingress.sv').exists() else []),GENERATED[1]]
    if natural:
        from wp2_qc267_ingress_pairs import RTL as front
        from wp2_qc267_natural_payload import MODULES
        checks=['rtl/qc267_quad_delay.sv','rtl/qc267_quad_checks.sv','rtl/qc267_quad_stop.sv'] if core_only else [
            'rtl/qc267_stream_checks.sv','rtl/qc267_stream_stop.sv']
        parts={'neon_qc267_first_use':parts['neon_qc267_first_use'],'neon_qc267_ingress_pairs':front,
               'neon_qc267_hard_terminal':['rtl/qc267_tile_ingress.sv',*checks,
                    'rtl/qc267_sign_store.sv','rtl/qc267_natural_retirement.sv','rtl/qc267_hard_terminal.sv'],
               ('neon_qc267_local_probe' if core_only else 'neon_qc267_probe_link'):['rtl/qc267_sign_store.sv','rtl/qc267_column_probe.sv','rtl/qc267_sixth_store.sv'],
               'neon_qc267_natural_payload':[p for p in MODULES if p.endswith('.sv')]}
    elif (work/'rtl/qc267_stream_checks.sv').exists():
        parts['neon_qc267_final_signs']=['rtl/qc267_control.sv','rtl/qc267_sign_column.sv',
            'rtl/qc267_tile_ingress.sv','rtl/qc267_stream_checks.sv','rtl/qc267_stream_stop.sv',
            'rtl/qc_outer_probe.sv','rtl/qc267_stream_bch.sv',
            *(['rtl/qc267_bch_banks.sv'] if (work/'rtl/qc267_bch_banks.sv').exists() else []),GENERATED[2]]
    shell=['rtl/qc267_stubs.sv','rtl/qc267_control.sv','rtl/qc_cyclic_admission.sv',
          *([] if core_only else ['rtl/qc267_hard_link.sv' if natural else 'rtl/qc_pair_buffer.sv']),'rtl/qc267_receiver.sv']
    for name,paths in {**parts,'receiver':shell}.items():
        (work/(name+'.sources')).write_text('\n'.join(paths)+'\n')
    if wait_terminal: await_terminal(work,cache,parts['neon_qc267_final_signs'])
    restore_parts(work,parts,cache)
    if (work/'rtl/qc267_bch_banks.sv').is_file():
        from wp2_qc267_stream_parts import synthesize
        synthesize(work)
    run_synthesis(work,TCL,['parts'])
    shutil.copyfile(work/'native.txt',work/'native-parts.txt')
    print('Receiver wrapper and all production peripherals synthesized. Waiting for matching frozen inner checkpoint.',flush=True)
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
        run_synthesis(work,TCL,['link','split'] if split else ['link'])
    except RuntimeError as exc:
        error=str(exc)
    files=build_inputs(work)+[TCL,'vivado/internal-clock.xdc','tools/wp2_qc267_impl.py']
    files.extend(p for p in ('vivado/qc267_parts-original.tcl','tools/wp2_qc267_impl.original.py') if (work/p).is_file())
    if (work/'stream-terminal-parts.json').is_file():
        files+=['tools/wp2_qc267_stream_parts.py','vivado/qc267_stream_terminal_parts.tcl']
    possible=['native-parts.txt','native.txt','production.json','reused-peripherals.json','native-parts-first-attempt.txt','native-verdict-default737.txt',
              'terminal-partition-proof.json','stream-terminal-parts.json','native-stream-terminal.txt','natural-resume.json',
              'stream-terminal-hierarchy.rpt','neon_qc267_bch_banks.rpt','neon_qc267_stream_checks.rpt',
              'linked-utilization.rpt','linked-hierarchy.rpt',
              'optimized-utilization.rpt','hierarchy.rpt','decision.txt','pblock-demand.rpt','boundary-demand.rpt',
              'slr2-pblock-demand.rpt','slr3-pblock-demand.rpt','internal-paths.txt','slr-paths.txt','sll-registers.txt',
              'internal-setup.rpt','internal-hold.rpt','route.rpt','timing.rpt','drc.rpt','utilization.rpt',
              'linked-receiver.dcp','routed-receiver.dcp']+[m+'.rpt' for m in parts]+[
                  f'slr{a}-slr{b}-{kind}.rpt' for a in (2,3) for b in (2,3) for kind in ('setup','hold')]
    logs=[f for f in possible if (work/f).is_file()]
    status=(work/'decision.txt').read_text().strip() if (work/'decision.txt').is_file() else 'native_error'
    record=dict(source='Vivado 2019.1 complete linked 267-lane QC+BCH production receiver, including real stop and ordered payload',
        production_sha256=identity,inner_checkpoint_sha256=checkpoint_sha,part='xcvu13p-flga2577-2-i',
        clock_ns=3.2,placement_slrs=[2,3] if split else [3],decision=status,route_gate=False,tool_error=error,
        matched_reachable_inner_modules=sorted(production),files_with_only_unreferenced_differences=unused_source_differences,
        utilization={p:utilization(work/p) for p in ('linked-utilization.rpt','optimized-utilization.rpt') if p in logs})
    if status=='routed':
        record.update(routed_measurements(work,split))
    publish_receiver('wp2-qc267-full-ooc',work,files,logs,record)
    if error: raise RuntimeError(error)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description='Synthesize a named peripheral of an existing frozen production run.')
    parser.add_argument('receiver',type=Path);parser.add_argument('top',nargs='?')
    parser.add_argument('--audit-boundaries',action='store_true')
    args=parser.parse_args()
    if args.audit_boundaries: publish_boundaries(args.receiver)
    elif args.top: peripheral_partition(args.receiver,args.top)
    else: parser.error('Specify the partition top or --audit-boundaries')

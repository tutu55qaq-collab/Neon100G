"""Build the same closed 267-lane receiver for both native XSim gates and OOC."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile

from common import ROOT, DEFAULT_BIN, digest, run_tool, stage
from wp2_hardware import publish
from wp2_qc267_geometry import PHASE_FRONTS,write_interfaces
from wp2_qc_parallel import RTL as BACK
from wp2_qc_recycling_awgn import physical_layout, write_geometry
from wp2_qc_recycling_inner import RTL as CORE, TOP, generate, map_tapped_updates


GENERATED = [TOP,'rtl/qc267_first_use.sv','rtl/qc267_final_signs.sv']
BENCH = 'sim/tb_qc267_receiver.sv'
DESIGN = list(dict.fromkeys(CORE+['rtl/qc_recycling_pair_ram.sv','rtl/qc_recycling_wide_ram.sv',
    *BACK,'rtl/qc_matrix_geometry.svh','rtl/qc_outer_probe.sv','rtl/qc_pair_buffer.sv',
    'rtl/qc_cyclic_admission.sv','rtl/qc267_control.sv','rtl/qc267_first_bank.sv','rtl/qc267_syndrome.sv',
    'rtl/qc267_sign_column.sv','rtl/qc267_verdict.sv','rtl/qc267_retirement.sv','rtl/qc267_receiver.sv']))
GENERATOR = ['tools/wp2_qc267_full.py','tools/wp2_qc267_geometry.py','tools/wp2_qc_recycling_inner.py',
    'tools/wp2_qc_recycling_awgn.py','tools/wp2_qc_recycling_control.py','tools/wp2_qc_recycling_fabric.py',
    'tools/wp2_qc_recycling_front.py','tools/wp2_qc_recycling_paired.py','results/wp2-qc-base.txt']


def design_files(front,joint_orbits=False,carry_rank=False,stream_checks=False):
    core=DESIGN+(['rtl/qc267_joint_orbit.sv'] if joint_orbits else [])
    if carry_rank: core+=['rtl/qc267_min_merge.sv']
    if front!='capture':
        core=[f for f in core if f!='rtl/qc267_first_bank.sv']+['rtl/qc267_tile_ingress.sv',
            *(['rtl/qc267_phase_ingress.sv'] if front in PHASE_FRONTS else [])]
    if stream_checks:
        core=[f for f in core if f not in ('rtl/qc267_syndrome.sv','rtl/qc267_verdict.sv')]
        core+=['rtl/qc267_stream_stop.sv','rtl/qc267_stream_bch.sv']
        if 'rtl/qc267_tile_ingress.sv' not in core: core.append('rtl/qc267_tile_ingress.sv')
    return core


def build_inputs(work):
    manifest=json.loads((work/'production.json').read_bytes())
    extra=['tools/wp2_qc267_tiles.py'] if (work/'tools/wp2_qc267_tiles.py').exists() else []
    if (work/'tools/wp2_qc267_stream_checks.py').exists(): extra.append('tools/wp2_qc267_stream_checks.py')
    if (work/'tools/wp2_qc267_bch_banks.py').exists(): extra.append('tools/wp2_qc267_bch_banks.py')
    if (work/'rtl/qc267_tapped_add.sv').exists(): extra.append('rtl/qc267_tapped_add.sv')
    return [*manifest['files'],*GENERATOR,*extra]


def publish_receiver(name,work,files,logs,result):
    old=ROOT/'results'/(name+'.json')
    if old.is_file():
        previous=json.loads(old.read_bytes())
        revision=previous['production_sha256']
        if revision!=result['production_sha256']:
            target=ROOT/'build/wp2-qc267-revisions'/revision/name
            if not (target/'receipt.json').is_file():
                shutil.copytree(ROOT/'build'/name,target,dirs_exist_ok=True)
                for f,h in {**previous['evidence_sha256'],**previous['inputs_sha256']}.items():
                    if digest(target/f)!=h: raise ValueError('Old receiver revision changed: '+f)
                shutil.copyfile(old,target/'receipt.json')
    publish(name,work,files,logs,result)


def sources(work,front='capture',joint_orbits=False,groups=12,slots=16,pair_slack=8,carry_rank=False,stream_checks=False,banked_hard=False,carry_writes=False):
    layout_file, _ = physical_layout(True,groups,True,pair_slack)
    layout = json.loads(layout_file.read_bytes())
    write_geometry(work,layout)
    generate(work,layout,independent=True,local_memory=True,joint_orbits=joint_orbits,carry_rank=carry_rank,carry_writes=carry_writes)
    geometry = write_interfaces(work,layout['schedule'],tiled=False if front=='capture' else front,
                                slots=slots,stream_checks=stream_checks,banked_hard=banked_hard)
    if groups!=12 or slots!=16:
        receiver=work/'rtl/qc267_receiver.sv'
        template=receiver.read_text()
        parameters='parameter GROUPS=12, INPUT_SLOTS=16, LEAD=84'
        if template.count(parameters)!=1: raise ValueError('Unexpected receiver parameter boundary')
        receiver.write_text(template.replace(parameters,f'parameter GROUPS={groups}, INPUT_SLOTS={slots}, LEAD=84'))
    generated=GENERATED+(['rtl/qc267_stream_checks.sv'] if stream_checks else [])
    if banked_hard: generated+=['rtl/qc267_bch_banks.sv']
    hashes = {f:digest(work/f) for f in design_files(front,joint_orbits,carry_rank,stream_checks)+generated}
    identity = sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()
    (work/'production.json').write_text(json.dumps(dict(rtl_sha256=identity,files=hashes,
        geometry_sha256=digest(work/'geometry.bin'),layout_sha256=digest(layout_file),geometry=geometry),indent=2)+'\n')
    return identity


def fixture(work, adaptive, words):
    path=ROOT/'sim/vectors/qc267-superframes.zip'
    manifest=json.loads(path.with_suffix('.json').read_bytes())
    if digest(path)!=manifest['bundle_sha256']: raise ValueError('Changed frozen superframes')
    mode='adaptive' if adaptive else 'forced'
    with ZipFile(path) as archive:
        def verified(name):
            data=archive.read(name)
            if sha256(data).hexdigest()!=manifest['files'][name]['sha256']: raise ValueError('Changed '+name)
            return data
        q4=verified(mode+'-q4.bin')[:words*32768]
        rounds=verified('adaptive-iterations.bin')[:words] if adaptive else bytes([6])*words
        frames=min(512,words*56972//(3536*8))
        tx=verified('application.bin')[:3524*frames]
    if adaptive and rounds[5]!=7: raise ValueError('Lost seventh-round witness')
    first,last=(32,480) if words==255 else (2,frames)
    (work/'case.txt').write_bytes(f'{words} {frames} {first} {last} {int(adaptive)}\n'.encode())
    (work/'passes.txt').write_bytes(''.join(f'{n}\n' for n in rounds).encode())
    (work/'app.bin').write_bytes(tx)
    cursor=tick=0
    with (work/'ingress.txt').open('w',encoding='ascii',newline='\n') as out:
        while cursor<len(q4):
            n=min((len(q4)-cursor)//8,sum((25*tick+k)%2112>=72 for k in range(25)))
            out.write(f"{n} {q4[cursor:cursor+8*n][::-1].hex() or '0'}\n")
            cursor+=8*n;tick+=1
    if not adaptive and words==255 and digest(work/'ingress.txt')!=manifest['forced_ingress_sha256']:
        raise ValueError('Different 1.60% wire cadence')
    return manifest[mode+'_source']


def elaboration(work):
    files=[BENCH,'production.json','compile.txt','elab.txt','xsim.dir/receiver/xsimk.exe']
    return {f:digest(work/f) for f in files}


def simulate(work,identity,case,words):
    adaptive=case=='adaptive'
    name=f'wp2-qc267-full-{case}-{words}-xsim'
    stimulus=fixture(work,adaptive,words)
    run_tool(DEFAULT_BIN,'xsim',['receiver','-R'],work,'sim.txt')
    log=(work/'sim.txt').read_text(errors='replace')
    match=re.search(r'QC267_COMPLETE ([^\n]+)',log)
    if not match: raise RuntimeError(log[-2000:])
    measured={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',match[1])}
    if digest(work/'app.bin')!=digest(work/'received-app.bin'): raise ValueError('Application SHA mismatch')
    rate=2.5*measured['window_bytes']/measured['window_cycles']
    expected_frames=min(512,words*56972//(3536*8))
    functional=(measured['frames']==expected_frames and measured['stalls']==0 and rate>=104)
    release=words==255 and functional
    logs=['compile.txt','elab.txt','sim.txt','case.txt','app.bin','ingress.txt','received-app.bin',
          'word-times.txt','frame-times.txt','passes.txt','production.json']
    if (work/'elaboration.json').is_file(): logs.append('elaboration.json')
    publish_receiver(name,work,build_inputs(work)+[BENCH],logs,dict(source='Vivado 2019.1 native XSim, received Q4 LLR to handshaken 512-bit application',
        production_sha256=identity,frozen_source=stimulus,seed=28570723,pre_fec_target=.0165 if adaptive else .016,
        measured=measured,steady_gbps=rate,input_window_gbps=2.5*measured['bytes']/measured['input_ticks'],
        first_to_last_app_gbps=2.5*measured['bytes']/(measured['ticks']-measured['first_app']),
        reset_to_last_gbps=2.5*measured['bytes']/measured['ticks'],known_byte_errors=0,gate_pass=release,
        short_window_pass=(functional if words==16 else None)))
    return functional if words in (16,255) else True


def run_cases(work,identity,selection,words):
    failed=[]
    for case in (('forced','adaptive') if selection=='both' else (selection,)):
        for previous in ('sim.txt','received-app.bin','frame-times.txt','word-times.txt'):
            (work/previous).unlink(missing_ok=True)
        try:
            if not simulate(work,identity,case,words): failed.append(case+' missed the full-speed gate')
        except (RuntimeError,ValueError) as exc:
            failed.append(case+': '+str(exc))
            logs=[n for n in ('production.json','compile.txt','elab.txt','sim.txt','case.txt','frame-times.txt',
                              'word-times.txt','received-app.bin') if (work/n).is_file()]
            frame_table=work/'frame-times.txt'
            publish_receiver(f'wp2-qc267-full-{case}-{words}-xsim',work,build_inputs(work)+[BENCH],logs,
                    dict(source='Incomplete native XSim regression of the production 267-lane RTL',
                         production_sha256=identity,gate_pass=False,reason=str(exc),
                         observed_frame_handshakes=len(frame_table.read_text().splitlines()) if frame_table.exists() else 0))
    if failed: raise RuntimeError('\n'.join(failed))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('prepare','compile','xsim','ooc'))
    parser.add_argument('--words',type=int,default=255,choices=range(6,256),metavar='6..255')
    parser.add_argument('--case',choices=('forced','adaptive','both'),default='both')
    parser.add_argument('--front',choices=('capture','tiled',*PHASE_FRONTS),default='capture')
    parser.add_argument('--inner',type=Path,help='identical pinned partition build for native checkpoint linking')
    parser.add_argument('--joint-orbits',action='store_true',help='encode regular posterior port increments jointly')
    parser.add_argument('--carry-rank',action='store_true',help='use dedicated carry taps to select the two normalized minima')
    parser.add_argument('--tapped-updates',action='store_true',help='include both the carry minimum tree and six/seven-bit tapped signed updates')
    parser.add_argument('--stream-checks',action='store_true',help='reduce QC syndromes at the final edge updates and share the sixth-pass BCH probe')
    parser.add_argument('--banked-hard',action='store_true',help='gather the 57 BCH groups in local dual-port sign banks')
    parser.add_argument('--groups',type=int,choices=(10,11,12),default=12,help='number of independent feedback visits before reusing a physical context')
    parser.add_argument('--input-slots',type=int,choices=(8,16),default=16,help='whole received words retained in the first-use banks')
    parser.add_argument('--pair-slack',type=int,default=8,choices=range(84),metavar='0..83')
    parser.add_argument('--parts-cache',type=Path,help='previous completed native receiver partitions with their production manifest')
    parser.add_argument('--slr2-boundary',action='store_true',help='place the ingress banks and checked BCH output in SLR2, and the remaining receiver in SLR3')
    parser.add_argument('--carry-writes',action='store_true',help='map the bounded binary posterior write routes in both native flows')
    parser.add_argument('--wait-terminal-cache',action='store_true',help='wait for a matching terminal partition already being synthesized in the specified cache')
    parser.add_argument('--resume-ooc',type=Path,help='resume the frozen full-link job after terminal partition recovery')
    parser.add_argument('--resume-sim',type=Path,help='reuse a completed elaboration of this exact production RTL and testbench')
    args=parser.parse_args()
    if args.carry_writes: args.tapped_updates=True
    if args.tapped_updates: args.carry_rank=True
    if args.banked_hard: args.stream_checks=True
    if args.wait_terminal_cache and (args.mode!='ooc' or not args.parts_cache):
        parser.error('A pending terminal partition requires OOC and --parts-cache')
    if args.resume_ooc:
        if args.mode!='ooc' or not args.inner: parser.error('Physical recovery requires ooc and --inner')
        from wp2_qc267_impl import resume_ooc
        return resume_ooc(args.resume_ooc,args.inner)
    if args.resume_sim:
        if args.mode!='xsim': parser.error('--resume-sim applies to XSim')
        work=args.resume_sim
        manifest=json.loads((work/'production.json').read_bytes())
        for f,h in manifest['files'].items():
            if digest(work/f)!=h: raise ValueError('Changed frozen snapshot RTL: '+f)
        if sha256(json.dumps(manifest['files'],sort_keys=True).encode()).hexdigest()!=manifest['rtl_sha256']:
            raise ValueError('Inconsistent production identity')
        receipt=work/'elaboration.json'
        if receipt.is_file():
            if elaboration(work)!=json.loads(receipt.read_bytes()): raise ValueError('Changed native XSim elaboration')
        elif (digest(work/BENCH)!=digest(ROOT/BENCH) or not (work/'xsim.dir/receiver/xsimk.exe').is_file() or
                'Built simulation snapshot receiver' not in (work/'elab.txt').read_text(errors='replace')):
            raise ValueError('Missing completed native legacy elaboration')
        return run_cases(work,manifest['rtl_sha256'],args.case,args.words)
    extra=['vivado/qc267_full.tcl','vivado/internal-clock.xdc','tools/wp2_qc267_impl.py'] if args.mode=='ooc' else []
    if args.front!='capture': extra+=['tools/wp2_qc267_tiles.py']
    if args.stream_checks: extra+=['tools/wp2_qc267_stream_checks.py']
    if args.banked_hard: extra+=['tools/wp2_qc267_bch_banks.py']
    if args.banked_hard and args.mode=='ooc': extra+=['tools/wp2_qc267_stream_parts.py','vivado/qc267_stream_terminal_parts.tcl']
    if args.tapped_updates: extra+=['rtl/qc267_tapped_add.sv']
    rtl=design_files(args.front,args.joint_orbits,args.carry_rank,args.stream_checks)
    work=stage(f'wp2-qc267-{args.mode}-{args.case}-{args.words}',rtl+GENERATOR+[BENCH,*extra])
    if args.tapped_updates: map_tapped_updates(work)
    identity=sources(work,args.front,args.joint_orbits,args.groups,args.input_slots,args.pair_slack,args.carry_rank,args.stream_checks,args.banked_hard,args.carry_writes)
    print(f'267-lane production SHA256 {identity}',flush=True)
    if args.mode=='prepare': return
    if args.mode=='ooc':
        from wp2_qc267_impl import implement
        implement(work,identity,args.inner,args.parts_cache,args.wait_terminal_cache,split=args.slr2_boundary)
        return
    files=[p for p in json.loads((work/'production.json').read_bytes())['files'] if p.endswith('.sv')]
    glbl=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*files,BENCH,str(glbl)],work,'compile.txt')
    if args.mode=='compile': return
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps',
                                 'tb_qc267_receiver','glbl','-s','receiver'],work,'elab.txt')
    (work/'elaboration.json').write_text(json.dumps(elaboration(work),indent=2)+'\n')
    run_cases(work,identity,args.case,args.words)


if __name__=='__main__':
    main()

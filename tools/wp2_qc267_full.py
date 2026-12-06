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
from wp2_qc_recycling_inner import RTL as CORE, TOP, generate


GENERATED = [TOP,'rtl/qc267_first_use.sv','rtl/qc267_final_signs.sv']
BENCH = 'sim/tb_qc267_receiver.sv'
DESIGN = list(dict.fromkeys(CORE+['rtl/qc_recycling_pair_ram.sv','rtl/qc_recycling_wide_ram.sv',
    *BACK,'rtl/qc_matrix_geometry.svh','rtl/qc_outer_probe.sv','rtl/qc_pair_buffer.sv',
    'rtl/qc_cyclic_admission.sv','rtl/qc267_control.sv','rtl/qc267_first_bank.sv','rtl/qc267_syndrome.sv',
    'rtl/qc267_sign_column.sv','rtl/qc267_verdict.sv','rtl/qc267_retirement.sv','rtl/qc267_receiver.sv']))
GENERATOR = ['tools/wp2_qc267_full.py','tools/wp2_qc267_geometry.py','tools/wp2_qc_recycling_inner.py',
    'tools/wp2_qc_recycling_awgn.py','tools/wp2_qc_recycling_control.py','tools/wp2_qc_recycling_fabric.py',
    'tools/wp2_qc_recycling_front.py','tools/wp2_qc_recycling_paired.py','results/wp2-qc-base.txt']


def design_files(front,joint_orbits=False):
    core=DESIGN+(['rtl/qc267_joint_orbit.sv'] if joint_orbits else [])
    if front=='capture': return core
    return [f for f in core if f!='rtl/qc267_first_bank.sv']+['rtl/qc267_tile_ingress.sv',
        *(['rtl/qc267_phase_ingress.sv'] if front in PHASE_FRONTS else [])]


def build_inputs(work):
    manifest=json.loads((work/'production.json').read_bytes())
    extra=['tools/wp2_qc267_tiles.py'] if (work/'tools/wp2_qc267_tiles.py').exists() else []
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


def sources(work,front='capture',joint_orbits=False):
    layout_file, _ = physical_layout(True,12,True)
    layout = json.loads(layout_file.read_bytes())
    write_geometry(work,layout)
    generate(work,layout,independent=True,local_memory=True,joint_orbits=joint_orbits)
    geometry = write_interfaces(work,layout['schedule'],tiled=False if front=='capture' else front)
    hashes = {f:digest(work/f) for f in design_files(front,joint_orbits)+GENERATED}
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
    release=(words==255 and measured['frames']==512 and measured['stalls']==0 and rate>=104)
    logs=['compile.txt','elab.txt','sim.txt','case.txt','app.bin','ingress.txt','received-app.bin',
          'word-times.txt','frame-times.txt','passes.txt','production.json']
    publish_receiver(name,work,build_inputs(work)+[BENCH],logs,dict(source='Vivado 2019.1 native XSim, received Q4 LLR to handshaken 512-bit application',
        production_sha256=identity,frozen_source=stimulus,seed=28570723,pre_fec_target=.0165 if adaptive else .016,
        measured=measured,steady_gbps=rate,input_window_gbps=2.5*measured['bytes']/measured['input_ticks'],
        first_to_last_app_gbps=2.5*measured['bytes']/(measured['ticks']-measured['first_app']),
        reset_to_last_gbps=2.5*measured['bytes']/measured['ticks'],known_byte_errors=0,gate_pass=release))
    return words!=255 or release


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
    parser.add_argument('--parts-cache',type=Path,help='previous completed native receiver partitions with their production manifest')
    parser.add_argument('--wait-terminal-cache',action='store_true',help='wait for a matching terminal partition already being synthesized in the specified cache')
    parser.add_argument('--resume-ooc',type=Path,help='resume the frozen full-link job after terminal partition recovery')
    parser.add_argument('--resume-sim',type=Path,help='reuse a completed elaboration of this exact production RTL and testbench')
    args=parser.parse_args()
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
            if digest(work/f)!=h or (f not in GENERATED and digest(ROOT/f)!=h): raise ValueError('Changed snapshot RTL: '+f)
        same_bench=digest(work/BENCH)==digest(ROOT/BENCH)
        if not same_bench or not (work/'xsim.dir/receiver/xsimk.exe').is_file():
            raise ValueError('Missing matching native XSim snapshot')
        return run_cases(work,manifest['rtl_sha256'],args.case,args.words)
    extra=['vivado/qc267_full.tcl','vivado/internal-clock.xdc','tools/wp2_qc267_impl.py'] if args.mode=='ooc' else []
    if args.front!='capture': extra+=['tools/wp2_qc267_tiles.py']
    rtl=design_files(args.front,args.joint_orbits)
    work=stage(f'wp2-qc267-{args.mode}-{args.case}-{args.words}',rtl+GENERATOR+[BENCH,*extra])
    identity=sources(work,args.front,args.joint_orbits)
    print(f'267-lane production SHA256 {identity}',flush=True)
    if args.mode=='prepare': return
    if args.mode=='ooc':
        from wp2_qc267_impl import implement
        implement(work,identity,args.inner,args.parts_cache,args.wait_terminal_cache)
        return
    files=[p for p in rtl+GENERATED if p.endswith('.sv')]
    glbl=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*files,BENCH,str(glbl)],work,'compile.txt')
    if args.mode=='compile': return
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps',
                                 'tb_qc267_receiver','glbl','-s','receiver'],work,'elab.txt')
    run_cases(work,identity,args.case,args.words)


if __name__=='__main__':
    main()

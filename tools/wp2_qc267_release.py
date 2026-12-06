"""Recompute the 267-lane release from native reports and the two actual output traces."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED,ZipFile

from common import ROOT,digest,write_plan
from ooc import read_metrics
from wp2_qc_batch_impl import utilization
from wp2_qc267_geometry import PHASE_FRONTS


def receipt(name):
    folder=ROOT/'build'/name
    record=ROOT/'results'/(name+'.json')
    if not record.is_file(): return folder,None
    data=json.loads(record.read_bytes())
    for file,checksum in data['evidence_sha256'].items():
        if digest(folder/file)!=checksum: raise ValueError('Evidence changed: '+name+'/'+file)
    return folder,data


def identity(folder,record):
    manifest=json.loads((folder/'production.json').read_bytes())
    for file,checksum in manifest['files'].items():
        if record['inputs_sha256'].get(file)!=checksum or digest(folder/file)!=checksum:
            raise ValueError('Production source changed: '+file)
    h=sha256(json.dumps(manifest['files'],sort_keys=True).encode()).hexdigest()
    if h!=record['production_sha256'] or h!=manifest['rtl_sha256']: raise ValueError('Production identity mismatch')
    return h


def simulation(case,bundle,manifest):
    name=f'wp2-qc267-full-{case}-255-xsim'
    folder,data=receipt(name)
    if not data: return dict(result='pending',evidence=name,passed=False)
    if not (folder/'production.json').is_file() or not data.get('measured'):
        return dict(result='incomplete',evidence=name,passed=False)
    production=identity(folder,data)
    frames=[tuple(map(int,line.split())) for line in (folder/'frame-times.txt').read_text().splitlines()]
    words=[tuple(map(int,line.split())) for line in (folder/'word-times.txt').read_text().splitlines()]
    if [r[0] for r in frames]!=list(range(1,513)) or [r[0] for r in words]!=list(range(255)):
        raise ValueError('Missed or duplicated frame/word in '+name)
    if any(b[1]<=a[1] for a,b in zip(frames,frames[1:])):
        raise ValueError('Nonmonotonic last-byte handshake')
    rounds=bundle.read('adaptive-iterations.bin') if case=='adaptive' else bytes([6])*255
    output=digest(folder/'received-app.bin')
    m=data['measured']
    numerator=8*(frames[479][2]-frames[31][2])
    interval=frames[479][1]-frames[31][1]
    rate=numerator*.3125/interval
    passed=(all(b==3524*f for f,_,b in frames) and bytes(r[2] for r in words)==rounds and
            m['llrs']==16711680 and m['groups']==14535 and m['stalls']==0 and
            m['bytes']==1804288 and output==manifest['files']['application.bin']['sha256'] and
            data['known_byte_errors']==0 and data['seed']==28570723 and rate>=104 and data['gate_pass'])
    return dict(result='passed' if passed else 'failed',passed=passed,evidence=name,production_sha256=production,
                ordered_words=len(words),sixth_word_passes=words[5][2],frames=len(frames),stalls=m['stalls'],
                application_bytes=m['bytes'],known_byte_errors=data['known_byte_errors'],window_frames=[32,480],
                window_cycles=interval,business_gbps=rate)


def physical():
    name='wp2-qc267-full-ooc'
    folder,data=receipt(name)
    if not data: return dict(result='pending',evidence=name,passed=False)
    h=identity(folder,data)
    result=dict(result=data['decision'],passed=False,evidence=name,production_sha256=h)
    linked=folder/'linked-utilization.rpt'
    if linked.name in data['evidence_sha256']: result['linked']=utilization(linked)
    optimized=folder/'optimized-utilization.rpt'
    if optimized.name in data['evidence_sha256']: result['optimized']=utilization(optimized)
    if data['decision'] in ('hard_stop','refit_required'):
        result['native_decision']=data['decision']
        result['result']='refit_required'
    if data['decision']=='routed':
        actual=read_metrics(folder)
        slack={k:float(v) for k,v in (line.split() for line in (folder/'internal-paths.txt').read_text().splitlines())}
        result.update(routed=actual,internal_slack_ns=slack)
        pass_base=(actual['dsp']==0 and actual['uram']<=292 and actual['bram36_equivalent']<=600 and
                   slack['setup']>=.100 and slack['hold']>=.020 and actual['route_errors']==0 and
                   actual['routable_nets']==actual['routed_nets'])
        result['passed']=pass_base and actual['lut']<=265000
        if pass_base and 265000<actual['lut']<=275000:
            result['result']='needs native SLR3 total including two FDE groups and 16 frontend lanes'
    return result


def archive(status):
    names=[status[k]['evidence'] for k in ('forced_six','adaptive_seven','slr3_ooc')]
    names+=['wp2-qc267-first_use-xsim','wp2-qc267-first-use-synth','wp2-qc267-front-native-audit',
            'wp2-qc267-first_use-tiled-xsim','wp2-qc267-first-use-tiled-synth','wp2-qc267-first_use-phase-xsim',
            'wp2-qc267-first-use-phase-synth','wp2-qc267-clustered-ring-stalls-xsim','wp2-qc267-clustered-ring-margin-ooc',
            'wp2-qc267-terminal-selector-xsim','wp2-qc267-terminal-partitioned-synth','wp2-qc267-verdict-partitions-xsim',
            *[f'wp2-qc267-first_use-{v}-traffic-xsim' for v in PHASE_FRONTS],
            *[f'wp2-qc267-first-use-{v}-synth' for v in PHASE_FRONTS if v!='phase'],
            'wp2-qc267-rank-synth','wp2-qc267-rank-xsim',
            'wp2-qc267-rank-carry-synth','wp2-qc267-rank-carry-xsim',
            'wp2-qc267-stream-checks-xsim','wp2-qc267-stream-checks-synth',
            'wp2-qc267-stream-terminal-g10-banked-xsim','wp2-qc267-stream-terminal-g10-banked-partitioned-xsim',
            'wp2-qc267-ticket-capacity-g10-t16-xsim','wp2-qc267-ticket-capacity-g10-t11-xsim',
            'wp2-qc267-first-use-fine-slots8-synth','wp2-qc267-first_use-fine-slots8-traffic-xsim',
            *[f'wp2-qc267-{v}-ring-ooc' for v in ('local','elastic','credit','clustered')],
            *[f'wp2-qc267-{v}-ring-{c}-xsim' for v in ('local','elastic','credit','clustered') for c in ('forced','adaptive')],
            'wp2-qc267-joint-orbit-xsim',
            'wp2-qc-recycling-inner-layer12-pinned-joint-local-paired-partitioned-synth-cyclic_memory_0',
            'wp2-qc-recycling-inner-layer12-pinned-joint-local-paired-partitioned-ooc',
            'wp2-qc-recycling-inner-layer10-delay24-pinned-joint-carry-local-paired-partitioned-synth-cyclic_memory_0',
            'wp2-qc-recycling-inner-layer10-delay24-pinned-joint-carry-local-paired-partitioned-ooc',
            'wp2-qc267-syndrome-xsim','wp2-qc267-retirement-xsim',
            'wp2-qc-recycling-inner-layer12-pinned-local-paired-independent-terminal-xsim',
            'wp2-qc-recycling-inner-layer12-pinned-local-paired-partitioned-ooc']
    directory=ROOT/'build/wp2-delivery'
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/'WP2-QC-267-原生证据.zip'
    manifest={}
    with ZipFile(path.with_suffix('.tmp'),'w',ZIP_DEFLATED,compresslevel=4) as out:
        def add(source,key,expected=None):
            content=source.read_bytes()
            checksum=sha256(content).hexdigest()
            if expected and expected!=checksum: raise ValueError('Report differs from receipt: '+key)
            out.writestr(key,content);manifest[key]=checksum
        add(ROOT/'results/wp2-qc267-release.json','release.json')
        add(ROOT/'docs/WP2-267路整核放行.md','WP2-267路整核放行.md')
        add(ROOT/'sim/vectors/qc267-superframes.json','frozen-superframes.json')
        for name in names:
            record=ROOT/'results'/(name+'.json')
            if not record.exists(): continue
            data=json.loads(record.read_bytes());folder=ROOT/'build'/name
            add(record,'receipts/'+record.name)
            for f,h in data['evidence_sha256'].items():
                if Path(f).suffix in ('.rpt','.json') or f in ('sim.txt','elab.txt','compile.txt','case.txt',
                        'word-times.txt','frame-times.txt','passes.txt','received-app.bin','internal-paths.txt','native.txt','native-parts.txt','decision.txt',
                        'native-parts-first-attempt.txt','native-verdict.txt','native-verdict-default737.txt',
                        'native-verdict-first-link.txt','native-stream-terminal.txt',
                        'first-use-ff.txt','ring-uram.txt','uram-registers.txt'):
                    add(folder/f,name+'/'+f,h)
        out.writestr('sha256.json',json.dumps(manifest,indent=2)+'\n')
    path.with_suffix('.tmp').replace(path)
    with ZipFile(path) as out:
        if out.testzip() or len(out.namelist())!=len(manifest)+1: raise ValueError('Unreadable evidence bundle')
    print(f'{path} ({len(manifest)} files, SHA256 {digest(path)})')


def main(pack=False):
    path=ROOT/'sim/vectors/qc267-superframes.zip'
    manifest=json.loads(path.with_suffix('.json').read_bytes())
    if digest(path)!=manifest['bundle_sha256']: raise ValueError('Changed frozen receiver stimulus')
    with ZipFile(path) as bundle: tests=[simulation(k,bundle,manifest) for k in ('forced','adaptive')]
    routed=physical()
    rows=[*tests,routed];identities=[r.get('production_sha256') for r in rows]
    same=None if any(h is None for h in identities) else len(set(identities))==1
    status=dict(lanes=267,part='xcvu13p-flga2577-2-i',clock_mhz=312.5,forced_six=tests[0],
                adaptive_seven=tests[1],slr3_ooc=routed,same_production_design=same,
                wp2_released=bool(same and all(r['passed'] for r in rows)),long_ber_test='WP6 optical measurement')
    write_plan(ROOT/'results/wp2-qc267-release.json',status)
    print(json.dumps(status,indent=2))
    if pack: archive(status)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',action='store_true')
    main(parser.parse_args().archive)

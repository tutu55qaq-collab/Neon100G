"""Archive the rejected link and flushed receiver observations after a requested stop."""
import argparse
import json
from pathlib import Path
import shutil
from zipfile import ZipFile

from common import ROOT,digest,stage
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization


def main(forced,adaptive,link):
    name='wp2-qc267-archived-original'
    files=['tools/wp2_qc267_stopped_baseline.py','sim/tb_qc267_receiver.sv','sim/vectors/qc267-superframes.json']
    work=stage(name,files);logs=[]
    def preserve(folder,source,dest):
        shutil.copyfile(folder/source,work/dest);logs.append(dest)
    inputs=json.loads((work/files[-1]).read_bytes())
    vectors=ROOT/'sim/vectors/qc267-superframes.zip'
    if digest(vectors)!=inputs['bundle_sha256']: raise ValueError('Changed frozen superframe')
    with ZipFile(vectors) as z: app=z.read('application.bin');rounds=z.read('adaptive-iterations.bin')
    identity=json.loads((link/'production.json').read_bytes())['rtl_sha256']
    cases={}
    for label,run in [('forced',forced),('adaptive',adaptive)]:
        if json.loads((run/'production.json').read_bytes())['rtl_sha256']!=identity: raise ValueError('Different receiver')
        if digest(run/'sim/tb_qc267_receiver.sv')!=digest(work/files[1]): raise ValueError('Changed legacy bench')
        for f in ('sim.txt','word-times.txt','frame-times.txt','received-app.bin','case.txt','production.json'):
            preserve(run,f,label+'-'+f)
        frames=[list(map(int,s.split())) for s in (run/'frame-times.txt').read_text().splitlines()]
        words=[list(map(int,s.split())) for s in (run/'word-times.txt').read_text().splitlines()]
        if not frames or any(f!=i or b!=3524*i for i,(f,_,b) in enumerate(frames,1)): raise ValueError('Frame sequence')
        if any(tag!=i or n!=(6 if label=='forced' else rounds[i]) for i,(tag,_,n) in enumerate(words)):
            raise ValueError('Wrong observed stop')
        partial=(run/'received-app.bin').read_bytes()
        if not partial or partial!=app[:len(partial)]: raise ValueError('Persisted application prefix mismatch')
        cases[label]=dict(completed_frames=len(frames),known_bytes_at_last_handshake=frames[-1][2],
                          captured_prefix_bytes=len(partial),captured_prefix_errors=0,ordered_words=words,complete_superframe=False)
    if cases['adaptive']['ordered_words'][5][2]!=7: raise ValueError('Missing sixth-word witness')
    for f in ('native.txt','linked-utilization.rpt','linked-hierarchy.rpt','production.json'):
        preserve(link,f,'original-'+f)
    halt=ROOT/'build/wp2-qc267-baseline-stop'
    for f in ('stopped.json','seventh-round-witness.json'): preserve(halt,f,f)
    result=dict(source='Native linked 267-lane receiver and two intentionally stopped native XSim runs',
                production_sha256=identity,linked=utilization(link/'linked-utilization.rpt'),cases=cases,
                seed=28570723,linked_checkpoint_sha256=digest(link/'linked-receiver.dcp'),
                routed=False,full_rate_qualified=False,same_digest_release=False)
    publish(name,work,files,logs,result)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('forced','adaptive','link'): p.add_argument(k,type=Path)
    a=p.parse_args();main(a.forced,a.adaptive,a.link)

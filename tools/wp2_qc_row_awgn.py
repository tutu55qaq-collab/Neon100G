"""Measure the alternative QC receive layer order on the exact independent AWGN seeds."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import shutil
from statistics import NormalDist
import subprocess

from common import ROOT,digest,write_plan
from wp2_compare import build
from wp2_top4_awgn import COUNTS


def main(workers,points,witness,forced,capture,clip15=False):
    if capture and (points!={165} or not witness or forced): raise ValueError('Capture the selected adaptive 1.65 percent received superframe')
    base=ROOT/'results/wp2-qc-sixbit.json';original=json.loads(base.read_bytes())
    proposal=ROOT/'results/wp2-qc-recycling-layer-permuted-search.json'
    schedule=json.loads(proposal.read_bytes());order=schedule['rows']
    if sorted(order)!=list(range(29)): raise ValueError('Invalid receiver order')
    driver='tools/wp2_qc_row_awgn.cpp';runner='tools/wp2_qc_row_awgn.py'
    files,work,env,exe=build([driver,runner],driver=driver)
    jobs=[]
    for p in original['points']:
        if round(10000*p['target']) not in points: continue
        for row in p['observations']:
            if not witness or row[0]==28570723: jobs.append((p['target'],row))
    if not jobs: raise ValueError('No matching AWGN fixtures')
    def trial(job):
        target,row=job;seed=row[0]
        folder=work/f'{target}-{seed}';folder.mkdir()
        (folder/'rows.txt').write_bytes((' '.join(map(str,order))+'\n').encode())
        option=['capture'] if capture else ['clip15'] if clip15 else []
        subprocess.run([str(exe),str(1/NormalDist().inv_cdf(1-target)),str(seed),str(int(forced)),*option],cwd=folder,env=env,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        counts=json.loads((folder/'qc_bch.json').read_bytes())
        for k in ('frames','words','coded_bits','application_bits','hard_errors_before_quantization','hard_errors_after_quantization'):
            if counts[k]!=row[original['columns'].index(k)]: raise ValueError('Changed transmitted frame or noise at '+k)
        stops=(folder/'passes.bin').read_bytes()
        flags=(folder/'stop-flags.bin').read_bytes()
        if len(stops)!=255 or len(flags)!=len(stops): raise ValueError('Incomplete received superframe')
        if not forced:
            for count,mask in zip(stops,flags):
                first=next((n for n in range(1,8) if mask&(1<<(n-1)) or (n==6 and mask&128)),7)
                if first!=count: raise ValueError('Receiver stop disagrees with its measured syndrome flags')
        return target,dict(seed=seed,counts={k:counts[k] for k in COUNTS},passes=''.join(map(str,stops)),stop_flags_hex=flags.hex())
    results={}
    if clip15:
        prior=json.loads((ROOT/'results/wp2-qc-adaptive.json').read_bytes())
        delivered=prior['columns'].index('delivered_frames')
        priority={(p['target'],row[0]):row[delivered] for p in prior['points'] if p['clip'] for row in p['observations']}
        for target in sorted({t for t,_ in jobs}):
            cases=sorted((job for job in jobs if job[0]==target),key=lambda job:priority[job[0],job[1][0]])
            for job in cases:
                _,row=trial(job);results.setdefault(target,[]).append(row)
                if row['counts']['delivered_frames']!=row['counts']['frames'] or row['counts']['known_application_errors']:
                    break
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for n,(target,row) in enumerate(pool.map(trial,jobs),1):
                results.setdefault(target,[]).append(row)
                if n%16==0: print(f'{n}/{len(jobs)} independent superframes',flush=True)
    summary=[]
    for target,rows in sorted(results.items()):
        totals={k:sum(row['counts'][k] for row in rows) for k in COUNTS}
        rounds=Counter(''.join(row['passes'] for row in rows))
        summary.append(dict(target_pre_fec=target,superframes=len(rows),totals=totals,rounds=rounds,
            rejected=totals['frames']-totals['delivered_frames'],observations=rows,
            sixth_word_at_seed_28570723=next((int(row['passes'][5]) for row in rows if row['seed']==28570723),None)))
    label='-'.join(map(str,sorted(points)))
    name='wp2-qc-recycling-layer-awgn-'+label+('-forced' if forced else '')+('-witness' if witness else '')
    if clip15: name+='-clip15'
    record=dict(source='Independent paired software AWGN, unchanged encoder, receive-only permutation of the existing 29 layers',
        schedule_sha256=digest(proposal),original_baseline_sha256=digest(base),points=summary,
        inputs_sha256={f:digest(work/f) for f in files},runner_sha256=digest(work/runner),
        force_six=forced,application_port_measured=False)
    if clip15:
        record.update(posterior_limit=15,selection='Frozen populations, prior failing seeds first; stop a point on its first observed counterexample',
                      all_32768_correct=all(p['totals']['frames']==32768 and p['rejected']==0 and not p['totals']['known_application_errors'] for p in summary))
    if capture:
        name+='-vectors';dest=ROOT/'build'/name;dest.mkdir(exist_ok=True,parents=True)
        source=work/'0.0165-28570723';level={}
        for output,input_name in (('ordered.bin','passes.bin'),('channel.bin','channel.bin'),('outer.bin','outer.bin'),('terminal.bin','terminal.bin')):
            shutil.copyfile(source/input_name,dest/output);level[output]=digest(dest/output)
        reference=ROOT/'build/wp2-qc-strict7-sixbit-vectors'
        if any(digest(reference/k)!=level[k] for k in ('channel.bin','terminal.bin')): raise ValueError('Changed real receive soft values or payload terminal oracle')
        record['fixture_sha256']=level
    write_plan(ROOT/'results'/(name+'.json'),record)
    print([(p['target_pre_fec'],p['totals']['delivered_frames'],p['rejected'],p['totals']['delivered_application_errors'],
            p['sixth_word_at_seed_28570723']) for p in summary])


if __name__=='__main__':
    cli=ArgumentParser();cli.add_argument('--workers',type=int,default=3)
    cli.add_argument('--points',nargs='+',type=int,default=[160,165]);cli.add_argument('--witness',action='store_true')
    cli.add_argument('--forced',action='store_true')
    cli.add_argument('--capture',action='store_true')
    cli.add_argument('--clip15',action='store_true',help='check five-bit posterior at the actual row order, stopping each point on a real counterexample')
    args=cli.parse_args()
    if args.clip15 and (args.forced or args.capture or args.witness): cli.error('Five-bit qualification needs the complete adaptive seed population')
    main(args.workers,set(args.points),args.witness,args.forced,args.capture,args.clip15)

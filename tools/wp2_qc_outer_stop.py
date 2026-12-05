"""Measure a sixth-pass decision from the received outer syndromes, on paired noise."""
from concurrent.futures import ThreadPoolExecutor
import argparse
import json
from statistics import NormalDist
import subprocess
from common import ROOT,digest
from wp2_compare import build
from wp2_top4_awgn import COUNTS


def run(six_bit=False):
    driver="tools/wp2_qc_profile.cpp";sources,work,env,exe=build([driver],driver=driver)
    baseline=ROOT/"results/wp2-qc-adaptive.json";raw=json.loads(baseline.read_bytes())
    tasks=[(p["target"],m,r) for p in raw["points"] if not p["clip"] and p["target"] in (.016,.0165,.017)
           for m in ((1,) if six_bit else (1,2)) for r in p["observations"]]
    def trial(job):
        target,mode,ref=job;seed=ref[0]
        path=work/f"{target}-{mode}-{seed}";path.mkdir()
        subprocess.run([str(exe),str(1/NormalDist().inv_cdf(1-target)),str(seed),"7","2" if six_bit else "0","1","0",str(mode)],
                       cwd=path,env=env,stderr=subprocess.DEVNULL,check=True)
        counters=json.loads((path/"qc_bch.json").read_bytes())
        seq=(path/"ordered.bin").read_bytes()
        for k in ("coded_bits","hard_errors_before_quantization","hard_errors_after_quantization"):
            if ref[raw["columns"].index(k)]!=counters[k]: raise ValueError("Unpaired noise")
        if len(seq)!=255 or (not six_bit and any((a!=int(b) and (a,int(b))!=(6,7)) for a,b in zip(seq,ref[-2]))):
            raise ValueError("Changed an iteration outside the sixth-pass decision")
        return target,mode,[seed,*[counters[k] for k in COUNTS],"".join(map(str,seq))]
    groups={}
    with ThreadPoolExecutor(max_workers=6) as pool:
        for n,(t,m,row) in enumerate(pool.map(trial,tasks),1):
            groups.setdefault((t,m),[]).append(row)
            if n%64==0: print(f"{n}/{len(tasks)} paired superframes",flush=True)
    points=[]
    for (target,mode),rows in sorted(groups.items()):
        sums={k:sum(r[j] for r in rows) for j,k in enumerate(COUNTS,1)}
        rounds=sum(sum(map(int,r[-1])) for r in rows)
        hull={}
        for n in (264,272):
            core=n*.3125*sums["delivered_frames"]*3524*8/(rounds*7424)
            protocol=31.25*3524*8/8448*sums["delivered_frames"]/sums["frames"]
            hull[n]=min(core,protocol)
        witness=next((int(r[-1][5]) for r in rows if r[0]==28570723),None)
        points.append(dict(target=target,sixth_outer_condition="all_57_zero_syndromes" if mode==1 else "all_57_bounded_decodable",
                           totals=sums,rejected_frames=sums["frames"]-sums["delivered_frames"],total_passes=rounds,
                           mean_passes=rounds/sums["words"],ideal_net_gbps_at_lanes=hull,word_five_passes_at_witness_seed=witness,observations=rows))
    result=dict(source="Paired software experiment, optional received BCH syndrome condition after pass six, same frozen QC/BCH, no TX-assisted scheduling",
                reference_sha256=digest(baseline),columns=["noise_seed",*COUNTS,"ordered_passes"],points=points,
                inputs_sha256={s:digest(work/s) for s in sources},runner_sha256=digest(ROOT/"tools/wp2_qc_outer_stop.py"))
    result["posterior_magnitude_limit"]=31 if six_bit else None
    filename="wp2-qc-sixbit.json" if six_bit else "wp2-qc-outer-stop.json"
    (ROOT/"results"/filename).write_bytes((json.dumps(result,separators=(",",":"))+"\n").encode())
    print([(p["target"],p["sixth_outer_condition"],p["rejected_frames"],p["ideal_net_gbps_at_lanes"]) for p in points],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--posterior-6bit",action="store_true")
    run(p.parse_args().posterior_6bit)

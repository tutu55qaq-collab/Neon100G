"""Measure the two proposed QC operating points on separately seeded payloads and noise."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from statistics import NormalDist
import subprocess
from common import ROOT,digest
from wp2_qc_awgn import qc_model
from wp2_top4_awgn import COUNTS


def run(workers,passes=6,outer_zero=False):
    if outer_zero:
        if passes!=7: raise ValueError("The sixth-pass outer condition applies to the adaptive seventh pass")
        from wp2_compare import build
        driver="tools/wp2_qc_profile.cpp"
        sources,model,env,exe=build([driver],driver=driver)
    else: sources,model,env,exe=qc_model()
    original=ROOT/"results/wp2-qc-working-points.json"
    control={}
    if passes!=6:
        base=json.loads(original.read_bytes())
        control={(p["target"],r[0]):dict(zip(base["columns"],r)) for p in base["points"] for r in p["observations"]}
    jobs=[(target,0x51000001+4099*i+band*0x1000000,0x69000017+8191*i+band*0x1000000)
          for band,target in enumerate((.015,.0155)) for i in range(512)]
    def trial(job):
        target,noise,payload=job
        dst=model/str(noise);dst.mkdir()
        sigma=1/NormalDist().inv_cdf(1-target)
        opts=[str(passes),"0","1","0","1",str(payload)] if outer_zero else [str(payload),"--passes",str(passes)]
        subprocess.run([str(exe),str(sigma),str(noise),*opts],cwd=dst,env=env,stderr=subprocess.DEVNULL,check=True)
        row=json.loads((dst/"qc_bch.json").read_bytes())
        if row["words"]!=255 or row["frames"]!=512: raise ValueError("Incomplete operating trial")
        if control:
            ref=control[target,noise]
            if ref["payload_seed"]!=payload or any(ref[k]!=row[k] for k in
                    ("hard_errors_before_quantization","hard_errors_after_quantization","coded_bits")):
                raise ValueError("Fresh-payload or AWGN population changed")
        return target,[noise,payload,*[row[k] for k in COUNTS]]
    rows={}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i,(target,row) in enumerate(pool.map(trial,jobs),1):
            rows.setdefault(target,[]).append(row)
            if i%128==0: print(f"{i}/{len(jobs)} independent QC superframes",flush=True)
    points=[]
    for t,obs in rows.items():
        sums={k:sum(a[j] for a in obs) for j,k in enumerate(COUNTS,2)}
        sums["rejected_frames"]=sums["frames"]-sums["delivered_frames"]
        sums["delivered_bits"]=sums["delivered_frames"]*3524*8
        points.append({"target":t,"quantization_before_hard_ber":sums["hard_errors_before_quantization"]/sums["coded_bits"],
                       "equivalent_delivered_seconds_at_104_gbps":sums["delivered_bits"]/104e9,
                       "independently_seeded_superframes":len(obs),"totals":sums,"observations":obs})
    output={"source":"Independent software AWGN with a fresh transmitted payload and fresh channel noise for every 512-frame superframe",
            "columns":["noise_seed","payload_seed",*COUNTS],"inputs_sha256":{f:digest(model/f) for f in sources},
            "runner_sha256":digest(ROOT/"tools/wp2_qc_working_point.py"),"points":points,"24h_1e_minus_15_confirmed":False}
    output["max_passes"]=passes
    output["sixth_outer_zero_stop"]=outer_zero
    if control: output["paired_six_pass_sha256"]=digest(original)
    suffix="-outer-zero" if outer_zero else ""
    path=original if passes==6 else ROOT/f"results/wp2-qc-working-points-{passes}pass{suffix}.json"
    temp=path.with_suffix(".tmp")
    temp.write_bytes((json.dumps(output,separators=(",",":"))+"\n").encode());temp.replace(path)
    print([(p["target"],p["totals"]["rejected_frames"],p["totals"]["delivered_application_errors"]) for p in points],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--workers",type=int,default=4)
    p.add_argument("--passes",choices=(6,7),type=int,default=6)
    p.add_argument("--outer-zero",action="store_true")
    options=p.parse_args();run(options.workers,options.passes,options.outer_zero)

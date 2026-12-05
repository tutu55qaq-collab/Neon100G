"""Check both repaired original failures and a fixed independent 1.70% AWGN holdout."""
import argparse
import json
import subprocess
from statistics import NormalDist
from common import ROOT,digest
from wp2_compare import build


def main(sweep=False):
    baseline=ROOT/"results/wp2-operating-ber-extended.json"
    population=json.loads(baseline.read_bytes())
    sources,work,env,exe=build()
    def run(seed,target=.017):
        sigma=1/NormalDist().inv_cdf(1-target)
        subprocess.run([str(exe),str(sigma),"release",str(seed),"span"],cwd=work,env=env,
                       check=True,stderr=subprocess.DEVNULL)
        row=json.loads((work/"product.json").read_bytes())
        return {"seed":seed,**row,**json.loads((work/"span-counters.json").read_bytes())}
    def aggregate(group):
        keys=("frames","words","coded_bits","hard_errors_before_quantization","application_bits","delivered_frames",
              "known_application_errors","crc_failed_frames","corrupt_payload_frames_before_crc",
              "crc_missed_corrupt_payload_frames","invalid_words","undetected_wrong_words","delivered_application_errors",
              "wrong_payload_bits_passing_crc_alone","frames_rejected_by_fec","delivered_corrupt_frames","attempted","certified")
        out={k:sum(row[k] for row in group) for k in keys}
        out["rejected_frames"]=out["frames"]-out["delivered_frames"]
        out["delivered_application_bits"]=out["delivered_frames"]*3524*8
        out["channel_ber"]=out["hard_errors_before_quantization"]/out["coded_bits"]
        return out
    if sweep:
        # Use paired noise across these two points, independent of development and the 1.70% holdout.
        frozen=json.loads((ROOT/"results/wp2-span-awgn.json").read_bytes())
        known={r["seed"] for r in population["points"]+frozen["fresh_seeds"]}
        seeds=[0x1b3c469+0x10b*j for j in range(64)]
        if not known.isdisjoint(seeds): raise ValueError("Noise set overlap")
        points=[]
        for target in (.016,.0165):
            rows=[run(seed,target) for seed in seeds]
            points.append({"target":target,"aggregate":aggregate(rows),"seeds":rows})
        result={"source":"Software AWGN with the frozen 64-candidate eBCH and rank-eight post-pass",
                "paired_noise_seeds_per_point":len(seeds),"points":points,
                "inputs_sha256":{f:digest(work/f) for f in sources}}
        (ROOT/"results/wp2-span-awgn-range.json").write_bytes((json.dumps(result,indent=2)+"\n").encode())
        for point in points: print(point["target"],point["aggregate"],flush=True)
        return
    original=[];replayed=[]
    for row in population["points"]:
        if row["invalid_words"]:
            updated=run(row["seed"])
            if updated["attempted"]!=row["invalid_words"] or updated["hard_errors_before_quantization"]!=row["hard_errors_before_quantization"]:
                raise ValueError("Changed original observations")
            original.append(updated);replayed.append(updated)
        else:
            original.append({**row,"attempted":0,"certified":0})
    holdout=[run(0x130a759+step*0x107) for step in range(128)]
    assert {r["seed"] for r in original}.isdisjoint(r["seed"] for r in holdout)
    result={"source":"Software AWGN, full 64 search plus an optional verified row-syndrome post-pass",
            "original_population":aggregate(original),"original_replayed_seeds":replayed,
            "original_reuse":"The post-pass is reached only on invalid words. All original seeds with any invalid word were rerun in full.",
            "fresh_holdout":aggregate(holdout),"fresh_seeds":holdout,
            "baseline_sha256":digest(baseline),"inputs_sha256":{f:digest(work/f) for f in sources}}
    (ROOT/"results/wp2-span-awgn.json").write_bytes((json.dumps(result,indent=2)+"\n").encode())
    print(result["original_population"],result["fresh_holdout"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sweep",action="store_true",help="Also qualify 1.60% and 1.65% using paired independent seeds")
    main(p.parse_args().sweep)

"""Check both repaired original failures and a fixed independent 1.70% AWGN holdout."""
import json
import subprocess
from statistics import NormalDist
from common import ROOT,digest
from wp2_compare import build


def main():
    baseline=ROOT/"results/wp2-operating-ber-extended.json"
    population=json.loads(baseline.read_bytes())
    sources,work,env,exe=build()
    sigma=1/NormalDist().inv_cdf(1-.017)
    def run(seed):
        subprocess.run([str(exe),str(sigma),"release",str(seed),"span"],cwd=work,env=env,
                       check=True,stderr=subprocess.DEVNULL)
        row=json.loads((work/"product.json").read_bytes())
        return {"seed":seed,**row,**json.loads((work/"span-counters.json").read_bytes())}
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
    result={"source":"Software AWGN, full 64 search plus an optional verified row-syndrome post-pass",
            "original_population":aggregate(original),"original_replayed_seeds":replayed,
            "original_reuse":"The post-pass is reached only on invalid words. All original seeds with any invalid word were rerun in full.",
            "fresh_holdout":aggregate(holdout),"fresh_seeds":holdout,
            "baseline_sha256":digest(baseline),"inputs_sha256":{f:digest(work/f) for f in sources}}
    (ROOT/"results/wp2-span-awgn.json").write_bytes((json.dumps(result,indent=2)+"\n").encode())
    print(result["original_population"],result["fresh_holdout"],flush=True)


if __name__=="__main__":main()

"""Verify the frozen QC/BCH fallback at the published seed and the same independent operating-point samples."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import shutil
from statistics import NormalDist
import subprocess
from common import ROOT,digest
from wp2_compare import build
from wp2_top4_awgn import COUNTS


def qc_model():
    driver="tools/wp2_qc_main.cpp"
    return build([driver],driver=driver)


def main(workers):
    sources,model,env,exe=qc_model()
    grid=json.loads((ROOT/"results/wp2-span-awgn-range.json").read_bytes())
    hold=json.loads((ROOT/"results/wp2-span-awgn.json").read_bytes())
    prior=json.loads((ROOT/"results/wp2-refined.json").read_bytes())
    original=next(r for r in prior["candidates"] if r["name"]=="qc_bch")
    points={.0168:[prior["noise_seed"]],.016:[r["seed"] for r in grid["points"][0]["seeds"]],
            .0165:[r["seed"] for r in grid["points"][1]["seeds"]],.017:[r["seed"] for r in hold["fresh_seeds"]]}
    for t in (.015,.0155,.01675,.0172): points[t]=[0x300c500+257*i for i in range(16)]
    graph=(ROOT/"results/wp2-qc-base.txt").read_text().splitlines()
    def trial(pair):
        target,seed=pair;path=model/f"{target}-{seed}";path.mkdir()
        capture=target==.0168
        opts={"NEON_CAPTURE_WORD_CENTER":"1","NEON_CAPTURE_RECEIVED_RECORDS":"1"} if capture else {}
        subprocess.run([str(exe),str(1/NormalDist().inv_cdf(1-target)),str(seed)],cwd=path,env=dict(env,**opts),
                       stderr=subprocess.DEVNULL,check=True)
        raw=json.loads((path/"qc_bch.json").read_bytes())
        if raw["frames"]!=512 or raw["k"]!=56972: raise ValueError("Wrong QC information geometry")
        if [r.rstrip() for r in (path/"qc-base.txt").read_text().splitlines()]!=graph:
            raise ValueError("Fallback QC matrix differs from the published lift")
        if capture:
            for k in ("hard_errors_before_quantization","hard_errors_after_quantization","delivered_frames",
                      "known_application_errors","delivered_application_errors","iteration_histogram"):
                if raw[k]!=original[k]: raise ValueError("Old 1.6758% positive control changed: "+k)
            dst=ROOT/"build/wp2-qc-awgn";dst.mkdir(parents=True,exist_ok=True)
            for f in [*path.glob("window-*"),*(path/k for k in ("tx-records.bin","rx-records.bin","frame-fec.bin","qc-base.txt"))]:
                shutil.copyfile(f,dst/f.name)
        return target,seed,raw
    jobs=[(t,s) for t,ss in points.items() for s in ss];rows={}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n,(t,s,r) in enumerate(pool.map(trial,jobs),1):
            rows.setdefault(t,[]).append([s,*[r[k] for k in COUNTS]])
            if n%32==0: print(f"QC {n}/{len(jobs)}",flush=True)
    outputs=[]
    for t,obs in rows.items():
        totals={k:sum(r[j] for r in obs) for j,k in enumerate(COUNTS,1)}
        totals["rejected_frames"]=totals["frames"]-totals["delivered_frames"]
        totals["delivered_application_bits"]=totals["delivered_frames"]*3524*8
        outputs.append({"target":t,"observations":obs,"totals":totals})
    dst=ROOT/"build/wp2-qc-awgn"
    out={"source":"Software AWGN, original 4-bit messages, normalized 3/4 layered QC, six iterations, interleaved thin BCH",
         "columns":["noise_seed",*COUNTS],"points":outputs,"base_graph_sha256":digest(ROOT/"results/wp2-qc-base.txt"),
         "inputs_sha256":{f:digest(model/f) for f in sources},
         "reference_capture_sha256":{f.name:digest(f) for f in dst.iterdir() if f.is_file() and (f.name.startswith("window-") or f.name in ("tx-records.bin","rx-records.bin","frame-fec.bin","qc-base.txt"))}}
    (ROOT/"results/wp2-qc-awgn.json").write_bytes((json.dumps(out,separators=(",",":"))+"\n").encode())
    for p in outputs: print(p["target"],p["totals"]["frames"],p["totals"]["rejected_frames"],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--workers",type=int,default=6)
    main(p.parse_args().workers)

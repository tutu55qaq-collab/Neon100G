"""Replay naturally rejected full-search AWGN words and check for a unique disagreement-erasure solution."""
import argparse
import csv
import json
from pathlib import Path
import shutil
from statistics import NormalDist
import subprocess
from common import ROOT,digest
from wp2_compare import build


def main(seeds, holdout=False):
    sources,work,env,exe=build()
    src="tools/wp2_stall_replay.cpp"
    shutil.copyfile(ROOT/src,work/src)
    header="neon100g/fec/syndrome_span.hpp"
    shutil.copyfile(ROOT/header,work/header)
    compiler=env.get("CXX") or shutil.which("g++",path=env["PATH"])
    replay=work/"stall-replay.exe"
    subprocess.run([compiler,"-O3","-std=c++14",src,"-o",str(replay)],cwd=work,env=env,check=True)
    rows=[]
    name="wp2-stall-holdout" if holdout else "wp2-stall-replay"
    dest=ROOT/"build"/name;dest.mkdir(parents=True,exist_ok=True)
    for seed in seeds:
        run=work/str(seed);run.mkdir()
        sigma=1/NormalDist().inv_cdf(1-.017)
        subprocess.run([str(exe),str(sigma),"release",str(seed),"flat"],env=dict(env,NEON_CAPTURE_FAILED_WORDS="1"),
                       cwd=run,check=True,stderr=subprocess.DEVNULL)
        data=json.loads((run/"product.json").read_bytes())
        for llr in sorted(run.glob("product-w*.llr")):
            stem=llr.stem
            output=subprocess.check_output([str(replay),stem],cwd=run,env=env,text=True)
            half=[{k:int(v) for k,v in d.items()} for d in csv.DictReader(output.splitlines())]
            if len(half)!=8: raise ValueError("Incomplete half-iterations")
            files={}
            for file in sorted(run.glob(stem+".*")):
                target=dest/(f"{seed}-"+file.name);shutil.copyfile(file,target);files[target.name]=digest(target)
            rows.append({"seed":seed,"word":stem,"halves":half,"capture_sha256":files})
        if len(list(run.glob("*.llr")))!=data["invalid_words"]+data["undetected_wrong_words"]:
            raise ValueError("Missing naturally rejected or falsely accepted word")
    out={"source":"C++ software replay of actual AWGN failures; CRC and sent word only used in terminal evaluation",
         "trial":"post-half erasure system on disagreeing positions; maximum 128 unknowns, full rank and zero syndrome required",
         "span_trial":"GF(2) row and column syndrome subspaces of rank at most eight, independent coordinate set with equal count, both product checks",
         "seeds":seeds,"words":rows,"inputs_sha256":{f:digest(work/f) for f in [*sources,src,header]}}
    out["population"]="fixed independent holdout" if holdout else "original extension"
    (ROOT/"results"/(name+".json")).write_bytes((json.dumps(out,indent=2)+"\n").encode())
    for record in rows: print(record["seed"],record["word"],record["halves"][-1],flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("seed",nargs="*",type=int)
    p.add_argument("--holdout",action="store_true",help="Replay the independent AWGN set without altering its decoder")
    a=p.parse_args()
    if not a.seed:
        if a.holdout:
            population=json.loads((ROOT/"results/wp2-span-awgn.json").read_bytes())
            a.seed=[r["seed"] for r in population["fresh_seeds"] if r["attempted"]]
        else:
            population=json.loads((ROOT/"results/wp2-operating-ber-extended.json").read_bytes())
            a.seed=[r["seed"] for r in population["points"] if r["invalid_words"] or r["undetected_wrong_words"]]
    main(a.seed,a.holdout)

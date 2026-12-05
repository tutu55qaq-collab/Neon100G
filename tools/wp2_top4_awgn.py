"""Paired 512-frame trials for the two pruned optical TPC schedules and their waterfall."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from statistics import NormalDist
import subprocess
from time import monotonic
from common import ROOT,digest
from wp2_compare import build

SCHEDULES=("64-64-16-1","64-32-16-1")
COUNTS=("frames","words","coded_bits","application_bits","hard_errors_before_quantization",
        "hard_errors_after_quantization","known_application_errors","invalid_words","undetected_wrong_words",
        "delivered_frames","delivered_application_errors","crc_failed_frames","corrupt_payload_frames_before_crc",
        "crc_missed_corrupt_payload_frames","sequence_failed_frames","frames_rejected_by_fec")


def main(workers):
    start=monotonic()
    driver="tools/wp2_top4_main.cpp"
    sources,model,env,exe=build([driver,"neon100g/fec/top4.hpp"],driver=driver)
    inputs={f:digest(model/f) for f in sources}
    range_file=ROOT/"results/wp2-span-awgn-range.json"
    hold_file=ROOT/"results/wp2-span-awgn.json"
    old=json.loads(range_file.read_bytes())["points"]
    baseline={p["target"]:p["seeds"] for p in old}
    baseline[.017]=json.loads(hold_file.read_bytes())["fresh_seeds"]
    points={p:[r["seed"] for r in rows] for p,rows in baseline.items()}
    waterfall_seeds=[0x300c500+257*i for i in range(16)]
    for p in (.015,.0155,.01675,.0172): points[p]=waterfall_seeds
    key=hashlib.sha256(json.dumps(inputs,sort_keys=True).encode()).hexdigest()
    cache=ROOT/"build/wp2-top4-awgn"/key
    cache.mkdir(parents=True,exist_ok=True)
    def trial(args):
        target,seed,schedule=args
        suffix=f"{round(target*100000)}-{seed}-{schedule}"
        saved=cache/(suffix+".json")
        if saved.is_file(): return args,json.loads(saved.read_bytes())
        folder=model/suffix;folder.mkdir()
        sigma=1/NormalDist().inv_cdf(1-target)
        subprocess.run([str(exe),str(sigma),"top4",str(seed),schedule],cwd=folder,env=env,check=True,stderr=subprocess.DEVNULL)
        raw=json.loads((folder/"product.json").read_bytes())
        if (raw["frames"],raw["words"],raw["application_bits"])!=(512,255,512*3524*8):
            raise ValueError("Incomplete trials cannot enter the waterfall")
        row={k:raw[k] for k in COUNTS}
        row["rejected_frames"]=row["frames"]-row["delivered_frames"]
        row["delivered_application_bits"]=row["delivered_frames"]*3524*8
        row["iterations"]=raw["iteration_histogram"]
        temp=cache/(model.name+"-"+suffix+".tmp")
        temp.write_text(json.dumps(row),encoding="ascii");temp.replace(saved)
        return args,row
    observed={}
    jobs=[(target,seed,schedule) for target,seeds in points.items() for seed in seeds for schedule in SCHEDULES]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for idx,(args,row) in enumerate(pool.map(trial,jobs),1):
            target,seed,schedule=args
            observed.setdefault((target,schedule),{})[seed]=row
            if idx%64==0: print(f"{idx}/{len(jobs)} paired trials, {monotonic()-start:.1f} seconds",flush=True)
    output=[]
    for (target,schedule),rows in observed.items():
        total={k:sum(r[k] for r in rows.values()) for k in (*COUNTS,"rejected_frames","delivered_application_bits")}
        peers={r["seed"]:r for r in baseline.get(target,[])}
        if peers:
            for seed,r in rows.items():
                if any(r[k]!=peers[seed][k] for k in ("coded_bits","hard_errors_before_quantization","hard_errors_after_quantization")):
                    raise ValueError("Comparison did not use identical quantized noise")
        output.append({"target":target,"schedule":schedule,"seeds":len(rows),"totals":total,
                       "baseline_rejected":sum(r["frames"]-r["delivered_frames"] for r in peers.values()) if peers else None,
                       "superframes_with_more_rejects":sum(r["rejected_frames"]>peers[s]["frames"]-peers[s]["delivered_frames"] for s,r in rows.items()) if peers else None,
                       "superframes_with_fewer_rejects":sum(r["rejected_frames"]<peers[s]["frames"]-peers[s]["delivered_frames"] for s,r in rows.items()) if peers else None,
                       "observations":[[s,*[r[k] for k in COUNTS]] for s,r in rows.items()]})
    result={"source":"Software AWGN using the existing encoder, noise, quantizer, frame checks and seeds",
            "top4":"Four distinct legal words, stable original mask order at equal cost",
            "nonweak_weight_reconstruction":[0,0,2,2,5,5,7,7],"last_round":"Hard t=2 row then column on previous decisions",
            "elapsed_seconds":monotonic()-start,"columns":["noise_seed",*COUNTS],"inputs_sha256":inputs,
            "baseline_sha256":{p.name:digest(p) for p in (range_file,hold_file)},"points":output}
    dest=ROOT/"results/wp2-top4-awgn.json";tmp=dest.with_suffix(".tmp")
    tmp.write_bytes((json.dumps(result,separators=(",",":"))+"\n").encode("ascii"));tmp.replace(dest)
    for p in output:
        t=p["totals"]; print(p["target"],p["schedule"],t["frames"],t["rejected_frames"],t["known_application_errors"],flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,default=7)
    main(parser.parse_args().workers)

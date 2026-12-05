"""Pair identical noisy words across posterior widths and retain chronological iteration counts."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
from statistics import NormalDist
import subprocess

from common import ROOT, digest
from wp2_compare import build
from wp2_top4_awgn import COUNTS


def run(workers):
    driver = "tools/wp2_qc_profile.cpp"
    sources, work, env, exe = build([driver], driver=driver)
    prior = json.loads((ROOT / "results/wp2-qc-awgn.json").read_bytes())
    wide = json.loads((ROOT / "results/wp2-qc-pass-budget.json").read_bytes())
    check = {(p["target"], row[0]): dict(zip(wide["columns"], row))
             for p in wide["points"] if p["max_passes"] == 7
             for row in p["observations"]}
    jobs = []
    for p in prior["points"]:
        target = p["target"]
        for row in p["observations"]:
            ref = dict(zip(prior["columns"], row))
            jobs.append((target, False, ref))
            if target in (.016, .0165):
                jobs.append((target, True, ref))
    jobs.sort(key=lambda j: (j[2]["noise_seed"] != 28570723, j[0] not in (.016, .0165)))
    dest = ROOT / "build/wp2-qc-adaptive"
    dest.mkdir(parents=True, exist_ok=True)
    def trial(job):
        target, clip, ref = job
        seed = ref["noise_seed"]
        path = work / f"{target}-{seed}-{int(clip)}"
        path.mkdir()
        capture = target == .0165 and seed == 28570723 and not clip
        args = [str(exe), str(1 / NormalDist().inv_cdf(1 - target)), str(seed), "7",
                str(int(clip)), "1", str(int(capture))]
        subprocess.run(args, cwd=path, env=env, stderr=subprocess.DEVNULL, check=True)
        raw = json.loads((path / "qc_bch.json").read_bytes())
        for k in ("coded_bits", "hard_errors_before_quantization", "hard_errors_after_quantization"):
            if raw[k] != ref[k]:
                raise ValueError(f"Different channel {target} {seed} {k}")
        if not clip and (target, seed) in check:
            if any(raw[k] != check[target, seed][k] for k in COUNTS):
                raise ValueError(f"Different seven-pass reference {target} {seed}")
        trace = (path / "ordered.bin").read_bytes()
        hist = dict(tuple(map(int, line.split())) for line in (path / "weights.txt").read_text().splitlines())
        if len(trace) != 255 or sum(hist.values()) != 255*57:
            raise ValueError("Incomplete observation")
        if capture:
            for name in ("channel.bin", "terminal.bin", "outer.bin", "ordered.bin"):
                shutil.copyfile(path/name, dest/name)
        return target, clip, [seed, *[raw[k] for k in COUNTS], "".join(map(str,trace)), hist]

    groups = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n,(target, clip, row) in enumerate(pool.map(trial, jobs), 1):
            groups.setdefault((target,clip), []).append(row)
            if n % 32 == 0: print(f"{n}/{len(jobs)} superframes", flush=True)
    points = []
    for (target,clip), rows in sorted(groups.items()):
        sums = {k:sum(r[j] for r in rows) for j,k in enumerate(COUNTS,1)}
        sums["rejected_frames"] = sums["frames"]-sums["delivered_frames"]
        iterations, weights = Counter(), Counter()
        for row in rows:
            iterations.update(map(int,row[-2]))
            weights.update(row[-1])
        points.append(dict(target=target, clip=clip, totals=sums, pass_histogram=dict(iterations),
                           constituent_residual_weights=dict(weights), observations=rows))
    result = dict(source="Software AWGN, original seed order within each superframe; transmitted bits only scored after decoding",
                  columns=["noise_seed",*COUNTS,"ordered_iterations","constituent_residual_weights"],points=points,
                  inputs_sha256={s:digest(work/s) for s in sources}, runner_sha256=digest(Path(__file__)),
                  witness_sha256={s:digest(dest/s) for s in ("channel.bin","terminal.bin","outer.bin","ordered.bin")})
    outfile = ROOT/"results/wp2-qc-adaptive.json"
    tmp = outfile.with_suffix(".tmp")
    tmp.write_bytes((json.dumps(result,separators=(",",":"))+"\n").encode())
    tmp.replace(outfile)
    print([(p["target"],p["clip"],p["totals"]["rejected_frames"]) for p in points],flush=True)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,default=8)
    run(parser.parse_args().workers)

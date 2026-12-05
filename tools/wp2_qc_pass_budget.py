"""Check whether cutting one worst-case QC pass preserves the operating gates."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from statistics import NormalDist
import subprocess
from common import ROOT, digest
from wp2_qc_awgn import qc_model
from wp2_top4_awgn import COUNTS


def main(test_gains):
    reference = ROOT / "results/wp2-qc-awgn.json"
    frozen = json.loads(reference.read_bytes())
    sources, work, env, exe = qc_model()
    jobs = []
    for point in frozen["points"]:
        target = point["target"]
        if target not in (.016, .0165, .0168, .017) or (test_gains and target==.017):
            continue
        for values in point["observations"]:
            original = dict(zip(frozen["columns"], values))
            if test_gains:
                for gain in (5,7,8):
                    jobs.append((target,5,gain,original))
            else:
                passes_to_test=(5,6,7) if target==.0168 else (7,) if target==.017 else (5,7)
                for passes in passes_to_test:
                    jobs.append((target,passes,6,original))

    def trial(job):
        target, passes, gain, original = job
        seed = original["noise_seed"]
        folder = work / f"{target}-{seed}-{passes}-{gain}"
        folder.mkdir()
        sigma = 1 / NormalDist().inv_cdf(1 - target)
        subprocess.run([str(exe), str(sigma), str(seed), "--passes", str(passes), "--gain-eighths", str(gain)], cwd=folder,
                       env=env, stderr=subprocess.DEVNULL, check=True)
        raw = json.loads((folder / "qc_bch.json").read_bytes())
        same = (COUNTS if passes == 6 else
                ("frames", "coded_bits", "hard_errors_before_quantization", "hard_errors_after_quantization"))
        if any(raw[k] != original[k] for k in same):
            raise ValueError("QC input population or six-pass positive control changed")
        return (target, passes, gain), [seed, *[raw[k] for k in COUNTS]]

    rows = {}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for key, row in pool.map(trial, jobs):
            rows.setdefault(key, []).append(row)
    points = []
    for (target, passes, gain), observations in sorted(rows.items()):
        totals = {k: sum(r[j] for r in observations) for j, k in enumerate(COUNTS, 1)}
        totals["rejected_frames"] = totals["frames"] - totals["delivered_frames"]
        totals["delivered_bits"] = totals["delivered_frames"] * 3524 * 8
        points.append(dict(target=target, max_passes=passes, gain_eighths=gain, observations=observations, totals=totals))
    result = dict(source="Paired software AWGN with the frozen graph, four-bit messages, thin BCH and separately stated normalization",
                  production_max_passes=6, columns=frozen["columns"], points=points,
                  six_pass_reference_sha256=digest(reference), runner_sha256=digest(ROOT / "tools/wp2_qc_pass_budget.py"),
                  inputs_sha256={f: digest(work / f) for f in sources})
    path = ROOT / "results" / ("wp2-qc-normalization.json" if test_gains else "wp2-qc-pass-budget.json")
    temp = path.with_suffix(".tmp")
    temp.write_bytes((json.dumps(result, separators=(",", ":")) + "\n").encode())
    temp.replace(path)
    print([(p["target"], p["max_passes"], p["gain_eighths"], p["totals"]["rejected_frames"]) for p in points], flush=True)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-gains",action="store_true")
    main(parser.parse_args().test_gains)

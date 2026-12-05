"""Exercise the approved decoder and tapered control on the same channel realizations."""
import json
import subprocess
from statistics import NormalDist
from common import ROOT, digest
from wp2_compare import build


def main():
    sources, work, env, exe = build()
    points = []
    for seed in (0x2a82c5, 0x1acb02):
        modes = {}
        for schedule in ("flat", "taper"):
            sigma = 1 / NormalDist().inv_cdf(1 - 0.0172)
            subprocess.run([str(exe), str(sigma), "release", str(seed), schedule],
                           env=env, cwd=work, check=True)
            row = json.loads((work / "product.json").read_text())
            row["pre_fec_ber"] = row["hard_errors_before_quantization"] / row["coded_bits"]
            row["passes"] = (row["delivered_frames"] == row["frames"] == 512 and
                             row["invalid_words"] == row["undetected_wrong_words"] ==
                             row["crc_failed_frames"] == row["known_application_errors"] == 0)
            modes[schedule] = row
        for key in ("hard_errors_before_quantization", "hard_errors_after_quantization", "zero_llrs"):
            if modes["flat"][key] != modes["taper"][key]:
                raise ValueError("Different channel realizations")
        points.append({"seed": seed, "schedules": modes})
    data = {"source": "C++ software, reference only used after decoding", "target_ber": 0.0172,
            "points": points, "taper_passes_both": all(p["schedules"]["taper"]["passes"] for p in points),
            "inputs_sha256": {**{f:digest(work/f) for f in sources},
                              "tools/wp2_release_vectors.py":digest(ROOT/"tools/wp2_release_vectors.py")}}
    (ROOT / "results/wp2-release-awgn.json").write_bytes((json.dumps(data, indent=2) + "\n").encode())
    for p in points:
        print(p["seed"], {k: r["delivered_frames"] for k, r in p["schedules"].items()})


if __name__ == "__main__":
    main()

"""Run a fixed independent AWGN population with new payloads as well as new noise on every superframe."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from statistics import NormalDist
import subprocess

from common import ROOT, digest
from wp2_compare import build

POPULATION = 1024
TARGET = .017
COUNTERS = ("frames", "words", "coded_bits", "application_bits", "hard_errors_before_quantization",
            "hard_errors_after_quantization", "known_application_errors", "invalid_words", "undetected_wrong_words",
            "delivered_frames", "delivered_application_errors", "corrupt_payload_frames_before_crc",
            "crc_missed_corrupt_payload_frames", "crc_failed_frames", "sequence_failed_frames",
            "frames_rejected_by_fec", "delivered_corrupt_frames", "attempted", "certified")


def main(workers):
    sources, model, env, binary = build()
    inputs = {filename: digest(model / filename) for filename in sources}
    baseline = json.loads((ROOT / "results/wp2-span-awgn.json").read_bytes())
    for header in ("bch.hpp", "product.hpp", "syndrome_span.hpp"):
        filename = "neon100g/fec/" + header
        if inputs[filename] != baseline["inputs_sha256"][filename]:
            raise ValueError("The decoder changed after the original holdout")
    seeds = [(0x2d7b3000 + 269 * i, 0xa43d0000 + 307 * i) for i in range(POPULATION)]
    provenance = {"target_pre_quantization_ber": TARGET, "noise_and_payload_seeds": seeds, "inputs": inputs}
    key = hashlib.sha256(json.dumps(provenance, sort_keys=True).encode()).hexdigest()
    cache = ROOT / "build/wp2-varied-awgn" / key
    cache.mkdir(parents=True, exist_ok=True)
    sigma = 1 / NormalDist().inv_cdf(1 - TARGET)

    def evaluate(pair):
        noise, payload = pair
        saved = cache / f"{noise}.json"
        if saved.exists():
            return json.loads(saved.read_bytes())
        folder = model / str(noise)
        folder.mkdir()
        subprocess.run([str(binary), str(sigma), "release", str(noise), "span", str(payload)],
                       cwd=folder, env=env, check=True, stderr=subprocess.DEVNULL)
        raw = json.loads((folder / "product.json").read_bytes())
        raw.update(json.loads((folder / "span-counters.json").read_bytes()))
        row = [noise, payload] + [raw[k] for k in COUNTERS]
        if raw["frames"] != 512 or raw["coded_bits"] != 255 * 65536 or raw["application_bits"] != 512 * 3524 * 8:
            raise ValueError("Incomplete AWGN superframe")
        # Different workers or simultaneous invocations can safely publish the same deterministic seed.
        temp = cache / (folder.parent.name + "-" + str(noise) + ".tmp")
        temp.write_bytes(json.dumps(row).encode())
        temp.replace(saved)
        return row

    observations = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for row, pair in zip(pool.map(evaluate, seeds), seeds):
            if row[:2] != list(pair) or len(row) != len(COUNTERS) + 2:
                raise ValueError("Invalid cached superframe")
            observations.append(row)
            if len(observations) % 128 == 0:
                print(f"AWGN {len(observations)}/{POPULATION}", flush=True)
    totals = {name: sum(row[index] for row in observations) for index, name in enumerate(COUNTERS, 2)}
    totals["rejected_frames"] = totals["frames"] - totals["delivered_frames"]
    totals["delivered_application_bits"] = totals["delivered_frames"] * 3524 * 8
    totals["pre_fec_ber"] = totals["hard_errors_before_quantization"] / totals["coded_bits"]
    totals["decoded_payload_ber_before_rejection"] = totals["known_application_errors"] / totals["application_bits"]
    totals["rejection_fraction"] = totals["rejected_frames"] / totals["frames"]
    totals["delivered_payload_ber"] = totals["delivered_application_errors"] / totals["delivered_application_bits"]
    if totals["undetected_wrong_words"] == 0:
        totals["zero_wrong_valid_words_95pct_upper_assuming_iid_words"] = -math.expm1(math.log(.05) / totals["words"])
    out = {"source": "Software AWGN; fixed population, independently seeded payload and noise for every superframe",
           "population": POPULATION, "target_pre_quantization_ber": TARGET, "sigma": sigma,
           "decoder": "four 64-candidate Chase rounds, verified rectangle, rank-eight row-subspace repair",
           "columns": ["noise_seed", "payload_seed", *COUNTERS], "observations": observations, "totals": totals,
           "inputs_sha256": inputs, "population_sha256": key, "script_sha256": digest(ROOT / "tools/wp2_varied_awgn.py")}
    path = ROOT / "results/wp2-varied-awgn.json"
    temp = path.with_suffix(".tmp")
    temp.write_bytes((json.dumps(out, separators=(",", ":")) + "\n").encode())
    temp.replace(path)
    print(totals, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    main(parser.parse_args().workers)

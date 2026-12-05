"""Verify the two native application traces and the matching SLR3 implementation."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from common import ROOT, digest


def load_result(name):
    path = ROOT / "results" / (name + ".json")
    return json.loads(path.read_bytes()) if path.exists() else None


def rtl_identity(record):
    partitions = {"rtl/qc_lane_shell.sv", "rtl/qc_engine_shell.sv"}
    return {name: value for name, value in record["inputs_sha256"].items()
            if name.startswith("rtl/") and name not in partitions}


def simulation(name, adaptive):
    record = load_result(name)
    if record is None:
        return {"evidence": name, "complete": False, "pass": False}, None
    if record.get("failure"):
        return {"evidence": name, "complete": False, "failure": record["failure"], "pass": False}, record
    directory = ROOT / "build" / name
    for filename in ("frame-times.txt", "word-times.txt", "passes.txt", "sim.txt"):
        if digest(directory / filename) != record["evidence_sha256"][filename]:
            raise ValueError("Changed native trace: " + filename)
    frames = [list(map(int, line.split())) for line in (directory / "frame-times.txt").read_text().splitlines()]
    words = [list(map(int, line.split())) for line in (directory / "word-times.txt").read_text().splitlines()]
    wanted = [int(line) for line in (directory / "passes.txt").read_text().splitlines()]
    c = record["counters"]
    if (len(words) != 255 or len(frames) != 512 or [row[0] for row in words] != list(range(255))
            or [row[2] for row in words] != wanted or c["llrs"] != 255 * 65536 or c["groups"] != 255 * 57
            or c["frames"] != 512 or c["bytes"] != 512 * 3524 or record["payload_bit_mismatches"] != 0):
        raise ValueError("Incomplete native full-superframe comparison")
    for i, (seq, tick, byte_count) in enumerate(frames, 1):
        if seq != i or byte_count != i * 3524 or (i > 1 and tick <= frames[i-2][1]):
            raise ValueError("Invalid application handshakes")
    if (record["adaptive"] != adaptive or (adaptive and (wanted[5] != 7 or record["noise_seed"] != 28570723))
            or (not adaptive and set(wanted) != {6})):
        raise ValueError("Wrong iteration configuration or noise fixture")
    def rate(first, last):
        return (frames[last-1][2] - frames[first-1][2]) * 2.5 / (frames[last-1][1] - frames[first-1][1])
    steady, witness, whole = rate(32, 480), rate(2, 18), rate(1, 512)
    return dict(evidence=name, complete=True, words=len(words), frames=len(frames), bytes=c["bytes"],
                stalls=c["stalls"], sixth_word_iterations=wanted[5], steady_gbps=steady,
                witness_gbps=witness, first_to_last_gbps=whole,
                cold_gbps=c["bytes"]*2.5/c["ticks"],
                **{"pass": min(steady,whole) >= 104 and (not adaptive or witness >= 104) and c["stalls"] == 0}), record


def placement(name):
    record = load_result(name)
    if not record or not record.get("routed"):
        return dict(evidence=name, complete=False, attempt_receipt_available=bool(record), routed=False, **{"pass": False}), record
    for file in ("utilization.rpt","internal-paths.txt","route.rpt","timing.rpt","unit.dcp"):
        if digest(ROOT/"build"/name/file) != record["evidence_sha256"][file]:
            raise ValueError("Changed implementation evidence: "+file)
    m = record["metrics"]
    paths = record["register_paths"]
    setup, hold = map(float, (paths["setup_slack_ns"], paths["hold_slack_ns"]))
    only_slr3 = all(counts[:3] == [0, 0, 0] for counts in m["physical_counts_slr0_to_slr3"].values())
    passed = (m["lut"] <= 265000 and m["dsp"] == 0 and m["uram"] <= 280 and m["bram36_equivalent"] <= 560
              and setup >= .100 and hold >= .020 and m["route_errors"] == 0 and m["routed_nets"] == m["routable_nets"]
              and only_slr3 and record.get("sixth_outer_zero_stop") and record["clock_ns"] == 3.2)
    return dict(evidence=name, complete=True, routed=True, lut=m["lut"], dsp=m["dsp"], uram=m["uram"],
                bram36=m["bram36_equivalent"], internal_setup_ns=setup, internal_hold_ns=hold,
                route_errors=m["route_errors"], **{"pass": bool(passed)}), record


def archive(names):
    destination = ROOT / "build/wp2-delivery/WP2-QC-272-原生报告.zip"
    destination.parent.mkdir(parents=True, exist_ok=True)
    manifest = {}
    with ZipFile(destination.with_suffix(".tmp"), "w", ZIP_DEFLATED, compresslevel=4) as bundle:
        def add(path, key, expected=None):
            data = path.read_bytes()
            actual = hashlib.sha256(data).hexdigest()
            if expected is not None and actual != expected:
                raise ValueError("Evidence differs from receipt: " + key)
            bundle.writestr(key, data)
            manifest[key] = actual
        for name in sorted(set(names)):
            receipt = load_result(name)
            if receipt is None:
                continue
            add(ROOT / "results" / (name+".json"), "results/" + name + ".json")
            folder = ROOT / "build" / name
            # HDL and native text are portable. Full dcp and large binary
            # stimuli remain in their per-run directory, addressed by SHA-256.
            for filename, checksum in receipt.get("evidence_sha256", {}).items():
                if Path(filename).suffix not in (".rpt", ".txt", ".svh", ".sv") or filename in {
                        "outer.txt", "ingress.txt", "seed.txt", "requests.txt", "responses.txt"}:
                    continue
                add(folder / filename, name + "/" + filename, checksum)
            for filename, checksum in receipt.get("inputs_sha256", {}).items():
                if not (folder / filename).is_file() or not filename.startswith(("rtl/", "vivado/", "sim/")):
                    continue
                add(folder / filename, name + "/" + filename, checksum)
        bundle.writestr("SHA256SUMS.txt", "".join(f"{v}  {k}\n" for k,v in sorted(manifest.items())))
    destination.with_suffix(".tmp").replace(destination)
    return dict(local_archive=destination.relative_to(ROOT).as_posix(), entries=len(manifest), sha256=digest(destination))


def candidate(force_name, adaptive_name, physical_name):
    prefix = "wp2-qc-full-272-leading-"
    forced, a = simulation(prefix + force_name + "-255-xsim", False)
    adaptive, b = simulation(prefix + adaptive_name + "-255-xsim", True)
    physical, c = placement("wp2-qc-full-272-" + physical_name)
    same = bool(a and b and c and rtl_identity(a) == rtl_identity(b) == rtl_identity(c))
    same_sim = bool(a and b and rtl_identity(a) == rtl_identity(b))
    return dict(forced_six=forced, adaptive_seven=adaptive, slr3_ooc=physical, same_xsim_rtl=same_sim,
                  same_xsim_and_implementation_rtl=same,
                  released=all(row["pass"] for row in (forced,adaptive,physical)) and same)


def main(pack):
    column = candidate("forced-strict","strict","ooc")
    # The 36-bank implementation was synthesized with inner-only early stop.
    # Its checkpoint cannot qualify the strict seven-pass functional image.
    forwarded = candidate("link-forced","link-strict","link-hier-ooc")
    compact = candidate("link-sixbit-forced","link-sixbit","link-sixbit-hier-ooc")
    output = dict(production_fec="QC-LDPC + 56 BCH(1023,1003) + 1 shortened BCH(824,804)",
                  column36=column,link29=forwarded,compact_link29_six_bit=compact,
                  actual_hardware_test=False,optical_test=False,released=any(x['released'] for x in (column,forwarded,compact)))
    name = "wp2-qc-full-release"
    file = ROOT / "results" / (name + ".json")
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes((json.dumps(output, indent=2)+"\n").encode()); tmp.replace(file)
    if pack:
        families = ("full-272*", "burst-records*", "burst-hard-cut*", "column36-posterior*", "link29-posterior*",
                    "batch*","1-check-sixbit-local-*","local-link-banks","pair-buffer*","banked-input-shell*",
                    "link-banks", "link-update*", "outer-zero-probe*", "quantization", "adaptive*", "outer-stop", "sixbit",
                    "working-points-7pass*")
        names = [p.stem for suffix in families for p in file.parent.glob("wp2-qc-" + suffix + ".json")]
        print(archive(names + [name]))
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",action="store_true")
    main(parser.parse_args().archive)

"""Drive two real decoder rows per clock and measure checked application payload over a full superframe."""
import argparse
import shutil
import subprocess
import zlib
from common import ROOT, digest, stage
from wp2_compare import build
from wp2_hardware import TCL, XDC, publish
from wp2_payload import BASE, SIZE, PAYLOAD_RTL, RECEIVER_RTL, capture, isolated_fec_rejection, route_payload, simulate_cases, wrap_case


def encoded_superframe(work, model, binary, env):
    subprocess.run([str(binary), "--encoded-superframe"], cwd=model, env=env, check=True)
    for filename in ("superframe-records.bin", "superframe-codewords.bin"):
        shutil.copyfile(model / filename, work / filename)
    received = (work / "superframe-codewords.bin").read_bytes()
    sent = (work / "superframe-records.bin").read_bytes()
    if len(received) != 255 * 8192 or len(sent) != 512 * SIZE:
        raise ValueError("Incomplete encoded superframe")
    rows = [(1, "0", f"{int.from_bytes(received[i:i+32], 'little'):064x}") for i in range(0, len(received), 32)]
    frames = [(7, sent[i:i + SIZE]) for i in range(0, len(sent), SIZE)]
    for i, (_, record) in enumerate(frames):
        if int.from_bytes(record[:8], "big") != BASE + i or int.from_bytes(record[-4:], "big") != zlib.crc32(record[:-4]):
            raise ValueError("Independent reference record verification failed")
    return 0, 0, BASE, rows, frames


def main(mode, full):
    unit = "receiver" if full else "payload"
    name = "wp2-paired-" + unit + "-" + mode
    files = [*PAYLOAD_RTL, "rtl/fec_paired_payload.sv"]
    if full:
        files.extend([*RECEIVER_RTL, "rtl/fec_paired_receiver.sv"])
    if mode == "ooc":
        files += [TCL, XDC]
        route_payload(name, "neon_fec_paired_" + unit, stage(name, files), files)
        return
    files += ["sim/tb_fec_payload.sv", "tools/wp2_payload.py", "tools/wp2_paired_payload.py"]
    if not full:
        sources, model, env, binary = build()
        files.extend(sources)
    work = stage(name, files)
    parent = ["wp2-window-xsim", "wp2-four-round-stream-xsim"]
    cases = [*capture(parent[0]), *capture(parent[1])]
    if not full:
        if any(digest(work / src) != digest(model / src) for src in sources):
            raise ValueError("Superframe encoder source mismatch")
        cases.extend([wrap_case(), isolated_fec_rejection(cases[0]), encoded_superframe(work, model, binary, env)])
    observed = simulate_cases(work, files, cases, "tb_fec_paired_" + unit)
    parents = {key: digest(ROOT / "results" / (key + ".json")) for key in parent}
    if full:
        rate_run = observed[2]
        if rate_run["rejected"] or rate_run["out_stalls"] or rate_run["bytes"] != 12 * 3524:
            raise ValueError("Incomplete LLR-to-application rate control")
        out = {"source": "Vivado 2019.1 full native XSim, LLR FIFO, four-round folded decoder, local column verification and two-row output",
               "input_boundary": "received signed LLRs", "source_capture_sha256": parents, "native_counters": observed,
               "accepted_payload_bit_mismatches": 0, "four_round_application_gbps_at_nominal_312_5_mhz":
               rate_run["bytes"] * 8 * .3125 / rate_run["ticks"]}
        publish(name, work, files, ["payload-input.txt", "compile.txt", "elab.txt", "sim.txt"], out)
        return
    whole = observed[-1]
    if whole["frames"] != 512 or whole["rejected"] or whole["bytes"] != 512 * 3524 or whole["out_stalls"]:
        raise ValueError("Incomplete checked superframe")
    if not any(row["in_stalls"] and row["out_stalls"] for row in observed):
        raise ValueError("Missing downstream congestion case")
    out = {"source": "Vivado 2019.1 native XSim, decoded row pairs through CRC and actual application handshakes",
           "input_boundary": "two adjacent hard-decoded rows of one product word per accepted input cycle",
           "source_capture_sha256": parents,
           "cases": ["independent AWGN 19976568", "independent AWGN 19992348", "six valid four-round words",
                     "superframe wrap with input gaps and output stalls", "CRC-good failed word", "complete superframe"],
           "native_counters": observed, "accepted_payload_bit_mismatches": 0, "full_superframe_coded_words": 255,
           "full_superframe_nominal_net_gbps": whole["bytes"] * 8 * .3125 / whole["ticks"],
           "one_row_protocol_ceiling_gbps_at_312_5_mhz": 512 * 3524 * 8 * .3125 / (255 * 256),
           "two_row_protocol_ceiling_gbps_at_312_5_mhz": 512 * 3524 * 8 * .3125 / (255 * 128)}
    publish(name, work, files, ["payload-input.txt", "superframe-codewords.bin", "superframe-records.bin",
                                "compile.txt", "elab.txt", "sim.txt"], out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("xsim", "ooc"))
    parser.add_argument("--full", action="store_true", help="Include the original LLR stream and local-column recovery")
    args = parser.parse_args()
    main(args.mode, args.full)

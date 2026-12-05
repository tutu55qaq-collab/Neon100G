"""Check actual received LLRs through all 29 QC layers, 57 BCH constituents, CRC and the app port."""
import argparse
import json
import re
import shutil
from statistics import NormalDist
import subprocess
import zlib
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage
from wp2_compare import build
from wp2_hardware import TCL, XDC, publish
from wp2_payload import BASE, PAYLOAD_RTL, SIZE, route_payload

TABLES = ["rtl/" + n + ".mem" for n in ("qc_column_bank", "qc_layer_banks", "qc_edge_banks",
                                          "qc_degrees", "qc_outer_log", "qc_outer_roots")]
LOGIC = ["rtl/qc_min_sum_lane.sv", "rtl/qc_layered_word.sv", "rtl/qc_outer_bch.sv",
         "rtl/qc_payload_receiver.sv", *PAYLOAD_RTL]
K = 56972


def observed_window(model,env,exe,manifest,passes):
    seed=28570723
    grid=next(p for p in manifest["points"] if p["target"]==.0165 and p.get("max_passes",6)==passes)
    control=next(dict(zip(manifest["columns"],r)) for r in grid["observations"] if r[0]==seed)
    for center in (1,4,7):
        directory=model/str(center);directory.mkdir()
        subprocess.run([str(exe),str(1/NormalDist().inv_cdf(1-.0165)),str(seed),"--passes",str(passes)],cwd=directory,
                       env=dict(env,NEON_CAPTURE_WORD_CENTER=str(center),NEON_CAPTURE_RECEIVED_RECORDS="1"),
                       stderr=subprocess.DEVNULL,check=True)
        raw=json.loads((directory/"qc_bch.json").read_bytes())
        if any(raw[k]!=v for k,v in control.items() if k!="noise_seed"): raise ValueError("Changed observed QC rejection")
        for trace in directory.glob("window-*"): shutil.copyfile(trace,model/trace.name)
    return (directory/"tx-records.bin").read_bytes()


def run(mode):
    name = "wp2-qc-receiver-" + mode
    reject = mode in ("observed-reject","seven-pass")
    seven = mode=="seven-pass"
    if reject: name="wp2-qc-"+mode+"-xsim"
    base = LOGIC + TABLES + ["tools/wp2_qc_tables.py", "results/wp2-qc-base.txt"]
    if mode == "ooc":
        files = base + [TCL, XDC]
        route_payload(name, "neon_qc_payload_receiver", stage(name, files), files)
        return
    tb = "sim/tb_qc_receiver.sv"
    driver = "tools/wp2_qc_main.cpp" if reject else "tools/wp2_qc_controls.cpp"
    sources, model, env, exe = build([driver], driver=driver)
    files = base + [tb, "tools/wp2_qc_receiver.py", *sources]
    work = stage(name, files)
    reference=ROOT / "results" / ("wp2-qc-pass-budget.json" if seven else "wp2-qc-awgn.json")
    provenance=json.loads(reference.read_bytes())
    if reject:
        tx=observed_window(model,env,exe,provenance,7 if seven else 6)
    else:
        capture = ROOT / "build/wp2-qc-awgn"
        for file, h in provenance["reference_capture_sha256"].items():
            if digest(capture / file) != h:
                raise ValueError("Changed noise capture: " + file)
            if file.startswith("window-") or file == "qc-base.txt":
                shutil.copyfile(capture / file, model / file)
        subprocess.run([str(exe)], cwd=model, env=env, check=True)
        tx = (capture / "tx-records.bin").read_bytes()
    words=7 if reject else 3
    frames=words*K//(8*SIZE)
    observations = []
    streams = {name: bytearray() for name in ("llr", "info", "status", "flags", "app")}
    for label in (("window",) if reject else ("window","control")):
        info = b""
        states = []
        for w in range(words):
            stem = model / f"{label}-{w}"
            raw = stem.with_suffix(".llr").read_bytes()
            bits = stem.with_suffix(".info").read_bytes()
            good, iterations = map(int, stem.with_suffix(".status").read_text().split())
            if len(raw) != 65536 or len(bits) != K or any(bit > 1 for bit in bits):
                raise ValueError("Incomplete QC word")
            streams["llr"].extend(x & 15 for x in raw)
            streams["info"].extend(bits)
            streams["status"].append((good << 3) | iterations)
            info += bits
            states.append([good, iterations])
        payload = bytearray()
        decisions = []
        errors = misses = damaged = 0
        for f in range(frames):
            begin = f * SIZE * 8
            end = begin + SIZE * 8
            record = bytes(sum(info[i+j] << (7-j) for j in range(8)) for i in range(begin, end, 8))
            ref = tx[f*SIZE:(f+1)*SIZE]
            crc = zlib.crc32(record[:-4]) == int.from_bytes(record[-4:], "big")
            seq = int.from_bytes(record[:8], "big") == BASE + f
            good = all(states[w][0] for w in range(begin//K, (end-1)//K+1))
            flags = (crc << 2) | (seq << 1) | good
            decisions.append(flags)
            diff = sum((x ^ y).bit_count() for x, y in zip(record[8:-4],ref[8:-4]))
            errors += diff;damaged += bool(diff);misses += bool(diff) and crc
            if flags == 7:
                payload.extend(ref[8:-4])
                if diff: raise ValueError("Terminal control unexpectedly exposes a corrupt payload")
        streams["flags"].extend(decisions)
        streams["app"].extend(payload.ljust(frames*3524, b"\0"))
        observations.append({"name":label, "word_status_iterations":states, "frame_crc_seq_fec":decisions,
                             "pre_crc_wrong_bits":errors,"damaged_frames":damaged,"crc_misses":misses})
    if seven:
        if (observations[0]["pre_crc_wrong_bits"] or set(observations[0]["frame_crc_seq_fec"])!={7}
            or observations[0]["word_status_iterations"][5]!=[1,7]):
            raise ValueError("Seventh-pass recovery did not match original AWGN window")
    elif reject:
        if observations[0]["pre_crc_wrong_bits"]<=0 or observations[0]["word_status_iterations"][5][0]:
            raise ValueError("Expected uncensored AWGN error at received word five")
    elif observations[0]["word_status_iterations"] != [[1,6]]*3 or set(observations[1]["frame_crc_seq_fec"]) == {7}:
        raise ValueError("Missing six-iteration stress or negative controls")
    for stream, values in streams.items():
        (work / (stream+".mem")).write_bytes("".join(format(x,"02x" if stream=="app" else "x")+"\n" for x in values).encode())
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*[p for p in LOGIC if p.endswith(".sv")],tb],work,"compile.txt")
    bench="tb_qc_seven_pass" if seven else "tb_qc_observed_reject" if reject else "tb_qc_receiver"
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","-L","unisims_ver","--timescale","1ns/1ps",bench,"-s","receiver"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["receiver","-R"],work,"sim.txt")
    log = (work/"sim.txt").read_text(errors="replace")
    matches = re.findall(r"NEON_QC_RECEIVER (case=\d+ .*?output_stalls=\d+)",log)
    if len(matches)!=len(observations) or "NEON_QC_RECEIVER_PASS" not in log: raise ValueError(log[-2000:])
    for obs,row in zip(observations,matches):
        counts={k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",row)}
        if counts["coded"]!=words*65536 or counts["info"]!=words*K or counts["accepted"]!=obs["frame_crc_seq_fec"].count(7):
            raise ValueError("Native QC counters do not match the independent decoder")
        obs["xsim"]=counts
        obs["nominal_application_gbps"]=counts["bytes"]*8*.3125/counts["ticks"]
    publish(name,work,files,[*(k+".mem" for k in streams),"compile.txt","elab.txt","sim.txt"],
            {"source":"Native Vivado 2019.1 XSim, folded full QC/BCH decoder from sequential 4-bit channel LLR to actual 512-bit application handshakes",
             "clock_mhz":312.5,"independent_awgn_capture":digest(reference),"max_passes":7 if seven else 6,
             "noise_seed":28570723 if reject else 0x2bc141,
             "frozen_base_edges":830,"disjoint_variable_banks":36,"cases":observations,"delivered_bit_mismatches":0})


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("xsim","ooc","observed-reject","seven-pass"))
    run(parser.parse_args().mode)

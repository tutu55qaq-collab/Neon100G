"""Verify the two native application traces and the matching SLR3 implementation."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from common import ROOT, digest


def load_result(name):
    path = ROOT / "results" / (name + ".json")
    return json.loads(path.read_bytes()) if path.exists() else None


def cyclic_evidence():
    """Report physical and receiver subcircuits without substituting them for complete-image gates."""
    out={}
    for label,suffix,logs in (
        ('physical_front','front-ooc',('route.rpt','utilization.rpt','internal-paths.txt')),
        ('address_feedback','control-step-ooc',('route.rpt','utilization.rpt','internal-paths.txt')),
        ('forced_ingress','reader-admitted-forced-xsim',('sim.txt','ingress.txt','requests.hex')),
        ('adaptive_ingress','reader-admitted-adaptive-xsim',('sim.txt','ingress.txt','requests.hex')),
        ('autonomous_reader','reader-ooc',('route.rpt','utilization.rpt','internal-paths.txt')),
        ('paired_inner_feedback','inner-paired-independent-xsim',('sim.txt','events.hex')),
        ('paired_inner_implementation','inner-paired-partitioned-ooc',('optimized-utilization.rpt','decision.txt')),
        ('incremental_address_sample','inner-local-paired-partitioned-synth-cyclic_memory_0',('cyclic_memory_0.rpt',)),
    ):
        name='wp2-qc-recycling-'+suffix
        record=load_result(name)
        if record is None:
            out[label]=dict(evidence=name,complete=False)
            continue
        for f in logs:
            if digest(ROOT/'build'/name/f)!=record['evidence_sha256'][f]:
                raise ValueError('Changed cyclic hardware evidence: '+name+'/'+f)
        out[label]=dict(evidence=name,complete=True)
        for k in ('checked_received_llrs','input_backpressure','ordered_word_releases','checked_posterior_updates',
                  'metrics','register_paths','decision','layout','routed'):
            if k in record: out[label][k]=record[k]
    return out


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
    for filename in ("case.txt", "ingress.txt", "outer.txt", "app.bin", "frame-times.txt", "word-times.txt",
                     "passes.txt", "sim.txt", "compile.txt", "elab.txt"):
        if digest(directory / filename) != record["evidence_sha256"][filename]:
            raise ValueError("Changed native trace: " + filename)
    frames = [list(map(int, line.split())) for line in (directory / "frame-times.txt").read_text().splitlines()]
    words = [list(map(int, line.split())) for line in (directory / "word-times.txt").read_text().splitlines()]
    wanted = [int(line) for line in (directory / "passes.txt").read_text().splitlines()]
    c = record["counters"]
    if "received-app.bin" in record["evidence_sha256"]:
        capture=directory/"received-app.bin"
        if (digest(capture)!=record["evidence_sha256"]["received-app.bin"] or digest(capture)!=record["evidence_sha256"]["app.bin"]
                or capture.stat().st_size!=c["bytes"]): raise ValueError("Different actual application bytes")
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
    # The testbench holds each nonempty ingress beat until ready. Count
    # offered pilot/training gaps as clocks and add every actual stall.
    source_clocks=source_chunks=0
    with (directory/"ingress.txt").open(encoding="ascii") as beats:
        for row in beats:
            source_clocks+=1
            source_chunks+=int(row.partition(" ")[0])
    if 16*source_chunks!=c["llrs"]: raise ValueError("Received LLR count and ingress record disagree")
    input_clocks=source_clocks+c["stalls"]
    if input_clocks>c["ticks"]: raise ValueError("Ingress ends after the measured final output")
    def rate(first, last):
        return (frames[last-1][2] - frames[first-1][2]) * 2.5 / (frames[last-1][1] - frames[first-1][1])
    steady, witness, whole = rate(32, 480), rate(2, 18), rate(1, 512)
    gaps=[(w[1]-previous[1],w[0],w[3]) for previous,w in zip(words,words[1:])]
    if any(t<=0 for t,_,_ in gaps): raise ValueError("Invalid codeword retirement order")
    longest=max(gaps)
    return dict(evidence=name, complete=True, words=len(words), frames=len(frames), bytes=c["bytes"],
                stalls=c["stalls"], sixth_word_iterations=wanted[5], steady_gbps=steady,
                witness_gbps=witness, first_to_last_gbps=whole,
                ingress_schedule_clocks=source_clocks,ingress_handshake_clocks=input_clocks,
                application_bits_per_ingress_duration_gbps=c["bytes"]*2.5/input_clocks,
                clocks_after_last_input=c["ticks"]-input_clocks,
                cold_gbps=c["bytes"]*2.5/c["ticks"],max_word_interval_clocks=longest[0],max_interval_ending_word=longest[1],
                intervals_over_200_clocks=len([1 for t,_,_ in gaps if t>200]),
                intervals_over_200_ending_on_main=len([1 for t,_,side in gaps if t>200 and not side]),
                **{"pass": min(steady,whole) >= 104 and (not adaptive or witness >= 104) and c["stalls"] == 0
                   and record.get("real_inner_decoder",True)}), record


def replay_comparison(mode):
    suffix=mode+"-xsim"
    names=["wp2-qc-full-272-leading-"+suffix,"wp2-qc-dispatch-replay-"+suffix]
    real, replay = (load_result(n) for n in names)
    if not real or not replay or any(r.get("failure") for r in (real,replay)):
        return dict(real=names[0], replay=names[1], complete=False)
    if replay.get("real_inner_decoder") is not False or real.get("real_inner_decoder",True) is not True:
        raise ValueError("Wrong decoder type for trace comparison")
    matches={}
    for f in ("ingress.txt","outer.txt","app.bin","passes.txt","word-times.txt","frame-times.txt"):
        hashes=[digest(ROOT/"build"/n/f) for n in names]
        if hashes!=[r["evidence_sha256"][f] for r in (real,replay)]:
            raise ValueError("Archived trace changed at "+f)
        matches[f]=hashes[0]==hashes[1]
    return dict(real=names[0],replay=names[1],complete=True,words=real["words"],frames=real["counters"]["frames"],
                matching_files=matches,matching_counters=real["counters"]==replay["counters"],
                exact=all(matches.values()) and real["counters"]==replay["counters"])


def placement(name):
    record = load_result(name)
    if not record or not record.get("routed"):
        status = dict(evidence=name, complete=False, attempt_receipt_available=bool(record), routed=False, **{"pass": False})
        if record:
            directory = ROOT / 'build' / name
            if 'stopped_after_native_capacity_failure' in record:
                note=directory/'physical-capacity-stop.json'
                if digest(note)!=record['evidence_sha256'][note.name] or json.loads(note.read_bytes())!=record['stopped_after_native_capacity_failure']:
                    raise ValueError('Changed physical capacity stop record')
                status['stopped_after_native_capacity_failure']=record['stopped_after_native_capacity_failure']
            stages = {}
            for filename in ('channel-cut-utilization.rpt','lane-utilization.rpt','shell-utilization.rpt','narrow-shell.rpt','narrow-linked.rpt',
                             'wide-shell.rpt','wide-linked.rpt','synth-utilization.rpt'):
                if filename not in record['evidence_sha256']:
                    continue
                path = directory/filename
                if digest(path) != record['evidence_sha256'][filename]:
                    raise ValueError('Changed native synthesis evidence: '+filename)
                values = {}
                for key, label in (('lut','CLB LUTs'),('bram36','Block RAM Tile'),('uram','URAM'),('dsp','DSPs')):
                    field = re.search(r'^\|\s*'+label+r'\s*\*?\s*\|\s*([\d,.]+)',path.read_text(errors='replace'),re.M)
                    if field: values[key] = float(field[1].replace(',',''))
                stages[filename] = values
            status['native_synthesis_stages'] = stages
            status['full_linked_utilization_available'] = 'synth-utilization.rpt' in stages
            status['timing_available'] = False
            if 'channel-cut-utilization.rpt' in stages and not status['full_linked_utilization_available']:
                native=directory/'native.txt'
                if digest(native)!=record['evidence_sha256']['native.txt']: raise ValueError('Changed helper-bank placement log')
                error=re.search(r'\[Place 30-640\][^\n]*?more RAMB36E2 cells[^\n]*?requires (\d+) of such cell types but only (\d+) compatible sites',native.read_text(errors='replace'))
                if error:
                    status['failed_stage']=('SLR3 placement of 256-lift main first-pass channel banks'
                        if record.get('scattered_helper_input') and record.get('posterior_banks')==29
                        else 'SLR3 placement of helper-bank cut with posterior writes disabled')
                    status['required_ramb36e2']=int(error[1])
                    status['available_slr3_ramb36e2']=int(error[2])
                    status['failed_cut_checkpoint_sha256']=record['evidence_sha256']['channel-cut.dcp']
            partition_name='wp2-qc-partition-narrow-sixbit-ooc'
            partition=load_result(partition_name)
            checkpoint=record['evidence_sha256'].get('narrow-linked.dcp')
            if checkpoint and partition and checkpoint==partition['parent_checkpoint_sha256']:
                native=ROOT/'build'/partition_name/'native.txt'
                if digest(native)!=partition['evidence_sha256']['native.txt']: raise ValueError('Changed helper placement log')
                if '[Place 30-640]' in native.read_text(errors='replace') and not partition['routed']:
                    status['physical_helper_failure']=dict(evidence=partition_name,checkpoint_sha256=checkpoint,
                        optimized=partition['measurements']['optimized-utilization.rpt'])
        return status, record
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
    native_reports = 0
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
            if name in ("wp2-qc-recycling-fabric","wp2-qc-recycling-paired-fabric") or re.fullmatch(r'wp2-qc-recycling-layer\d+-fabric',name):
                add(folder/"layout.json",name+"/layout.json",receipt["layout_sha256"])
            # HDL and native text are portable. Full dcp and large binary
            # stimuli remain in their per-run directory, addressed by SHA-256.
            for filename, checksum in receipt.get("evidence_sha256", {}).items():
                if (Path(filename).suffix not in (".rpt", ".txt", ".svh", ".sv", ".mem") and filename!="physical-capacity-stop.json") or filename in {
                        "outer.txt", "ingress.txt", "seed.txt", "requests.txt", "responses.txt"}:
                    continue
                add(folder / filename, name + "/" + filename, checksum)
                if filename.endswith('.rpt'): native_reports += 1
            for filename, checksum in receipt.get("inputs_sha256", {}).items():
                if not filename.startswith(("rtl/", "vivado/", "sim/", "tools/", "results/", "neon100g/")):
                    continue
                source = folder / filename
                if not source.is_file():
                    source = ROOT / filename
                    if not source.is_file() or digest(source) != checksum: continue
                key = name + "/" + filename
                if key not in manifest: add(source, key, checksum)
        add(ROOT/'docs/WP2-QC整核与七轮验收.md', 'docs/WP2-QC整核与七轮验收.md')
        add(ROOT/'tools/wp2_qc_release.py', 'tools/wp2_qc_release.py')
        bundle.writestr("SHA256SUMS.txt", "".join(f"{v}  {k}\n" for k,v in sorted(manifest.items())))
    destination.with_suffix(".tmp").replace(destination)
    return dict(local_archive=destination.relative_to(ROOT).as_posix(), entries=len(manifest), native_rpt_count=native_reports, sha256=digest(destination))


def candidate(force_name, adaptive_name, physical_name):
    prefix = "wp2-qc-full-272-leading-"
    forced, a = simulation(prefix + force_name + "-255-xsim", False)
    adaptive, b = simulation(prefix + adaptive_name + "-255-xsim", True)
    physical, c = placement("wp2-qc-full-272-" + physical_name)
    def design(record):
        return (rtl_identity(record),record.get("helper_period",17),record.get("oldest_ready_helper",False),
                record.get("work_balanced","off"),record.get("scattered_helper_input",False),
                record.get("folded_helper_decisions",False),record.get("streamed_helper_syndrome",False),
                record.get("folded_main_decisions",False),record.get("buffered_main_output",False),record.get("main_commit_queue",False),record.get("prefetched_main_channel",False),
                record.get("posterior_banks"),record.get("posterior_magnitude_limit"))
    same = bool(a and b and c and design(a) == design(b) == design(c))
    same_sim = bool(a and b and design(a) == design(b))
    return dict(forced_six=forced, adaptive_seven=adaptive, slr3_ooc=physical, same_xsim_rtl=same_sim,
                  same_xsim_and_implementation_rtl=same,
                  released=all(row["pass"] for row in (forced,adaptive,physical)) and same)


def main(pack):
    column = candidate("forced-strict","strict","ooc")
    # The 36-bank implementation was synthesized with inner-only early stop.
    # Its checkpoint cannot qualify the strict seven-pass functional image.
    forwarded = candidate("link-forced","link-strict","link-hier-ooc")
    compact = candidate("link-sixbit-forced","link-sixbit","link-sixbit-hier-ooc")
    schedule="period25-oldest-adaptive-balance"
    balanced=candidate("forced-strict-"+schedule,"strict-"+schedule,"strict-"+schedule+"-hier-ooc")
    compact_schedule=schedule+"-scatter-scan-mainhold-queue"
    buffered=candidate("link-sixbit-forced-"+compact_schedule,"link-sixbit-"+compact_schedule,
                       "link-sixbit-"+compact_schedule+"-hier-ooc")
    prefetched=compact_schedule+"-prefetch-ahead"
    early=candidate("link-sixbit-forced-"+prefetched,"link-sixbit-"+prefetched,"link-sixbit-"+prefetched+"-hier-ooc")
    witness_name="wp2-qc-ahead-memory-occupancy-ooc"
    witness=load_result(witness_name)
    if witness and witness.get("placement_failure"):
        folder=ROOT/"build"/witness_name
        for path in ("optimized-utilization.rpt","demand.rpt","native.txt"):
            if digest(folder/path)!=witness["evidence_sha256"][path]:
                raise ValueError("Changed physical memory capacity evidence: "+path)
        same_sources={}
        diff_files=("qc_link_layout.svh","qc_link_update.sv","qc_matrix_engine.sv","qc_full_receiver.sv",
                    "qc_wide_post.sv","qc_channel_prefetch.sv","qc_prefetch_map.svh")
        for gate in ("forced_six","adaptive_seven","slr3_ooc"):
            record=load_result(early[gate]["evidence"])
            if record:
                same_sources[gate]=all(record["inputs_sha256"].get("rtl/"+p)==witness["inputs_sha256"]["rtl/"+p] for p in diff_files)
        early["slr3_ooc"]["physical_memory_subset"]=dict(evidence=witness_name,
            optimized=witness["linked_optimized"],native_placement_error=witness["placement_failure"],
            verified_source_matches=same_sources,complete_receiver=False)
    output = dict(production_fec="QC-LDPC + 56 BCH(1023,1003) + 1 shortened BCH(824,804)",
                  column36=column,link29=forwarded,compact_link29_six_bit=compact,work_balanced_column36=balanced,
                  buffered_main_compact_link29=buffered,prefetched_main_compact_link29=early,
                  cyclic267_subcircuits=cyclic_evidence(),actual_hardware_test=False,optical_test=False,
                  released=any(x['released'] for x in (column,forwarded,compact,balanced,buffered,early)))
    output["replay_against_real_traces"]=[replay_comparison(m) for m in [
        "link-sixbit-"+schedule+"-scatter-scan-9","forced-strict-"+schedule+"-255","strict-"+schedule+"-255",
        "link-sixbit-forced-"+compact_schedule+"-255","link-sixbit-"+compact_schedule+"-255",
        "link-sixbit-forced-"+prefetched+"-255","link-sixbit-"+prefetched+"-255"]]
    name = "wp2-qc-full-release"
    file = ROOT / "results" / (name + ".json")
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes((json.dumps(output, indent=2)+"\n").encode()); tmp.replace(file)
    if pack:
        families = ("full-272*", "burst-records*", "burst-hard-cut*", "column36-posterior*", "link29-posterior*",
                    "batch*","1-check-sixbit-local-*","local-link-banks","grouped-link-banks","bank-groups","pair-buffer*","banked-input-shell*",
                    "dispatch-replay*","partition-narrow*","near-*","ordered-*","fixed-layer*","fixed-state*","fixed-compute*","segmented-ports*","phase-endpoints*","scatter*","scan-syndrome*","main256-hard*","channel-prefetch*",
                    "recycling-*", "ahead-memory-occupancy*", "link-banks", "link-update*", "outer-zero-probe*", "quantization", "adaptive*", "outer-stop", "sixbit",
                    "working-points-7pass*")
        names = [p.stem for suffix in families for p in file.parent.glob("wp2-qc-" + suffix + ".json")]
        print(archive(names + [name]))
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",action="store_true")
    main(parser.parse_args().archive)

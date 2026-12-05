"""Reconstruct the WP2 decision from native endpoint counters, FPGA reports and all measured SRAM mappings."""
import json
import math
import re
from itertools import product
from common import ROOT,digest


def choose_mix(count,choices,perimeter):
    # Integer resources measured in half RAMB36 units. Keep the lowest LUT
    # count for each reachable assignment of the hard RAM during allocation.
    uram_budget=200-perimeter["uram"]
    bram_budget=round(2*(250-perimeter["bram36"]))
    if min(uram_budget,bram_budget)<0: raise ValueError("Peripherals exceed hard RAM capacity")
    # Index work in batches of eight checks. Larger tiles can overshoot the
    # required update count. Their full resource cost always applies.
    by_work=[{} for _ in range(count+1)]
    by_work[0][0,0]=0,()
    for current in range(count):
        for (u,b),(lut,allocation) in by_work[current].items():
            for i,tile in enumerate(choices):
                nu=u+tile["uram"]
                nb=b+round(2*tile["bram36"])
                if nu>uram_budget or nb>bram_budget:
                    continue
                target=min(count,current+tile["lanes"]//8)
                costs=by_work[target]
                candidate=lut+tile["lut"]
                if (nu,nb) not in costs or candidate<costs[nu,nb][0]:
                    costs[nu,nb]=candidate,allocation+(i,)
        by_work[current].clear()
    if not by_work[count]:
        return None
    (u,b),(lut,allocation)=min(by_work[count].items(),key=lambda item:item[1][0])
    return {"checks_per_clock":sum(choices[i]["lanes"] for i in allocation),
            "estimated_lut":lut+perimeter["lut"],"lut_above_wp2_budget":lut+perimeter["lut"]-250000,
            "estimated_total_uram":u+perimeter["uram"],"estimated_total_bram36":b/2+perimeter["bram36"],
            "tiles":{c["name"]:allocation.count(i) for i,c in enumerate(choices) if allocation.count(i)}}


def main():
    consumed={}
    def read(name):
        f=ROOT/"results"/(name+".json")
        r=json.loads(f.read_bytes());consumed[f.name]=digest(f)
        for k,h in {**r.get("inputs_sha256",{}),**r.get("evidence_sha256",{})}.items():
            native=ROOT/"build"/name/k
            if "evidence_sha256" in r and (not native.is_file() or digest(native)!=h):
                raise ValueError("Missing or changed native artifact "+str(native))
        return r
    previous=read("wp2-top4-gate")
    if not previous["stop_chase_and_switch_to_qc_ldpc_bch"]: raise ValueError("Unexpected TPC decision")
    sw=read("wp2-qc-awgn");low=read("wp2-qc-working-points")
    full=read("wp2-qc-burst-xsim");serial=read("wp2-qc-receiver-xsim")
    full_route=read("wp2-qc-burst-ooc");serial_route=read("wp2-qc-receiver-ooc")
    forward_route=read("wp2-qc-forward-1-fabric-ultra-bounded-inferred-ooc")
    outer=read("wp2-qc-parallel-payload-xsim");outer_route=read("wp2-qc-parallel-payload-ooc")
    bounded=read("wp2-qc-outer-exhaustive-xsim");regression=read("wp2-shared-fragment-regression")
    native=full["native_counters"]
    if native["llrs"]!=589824 or native["info"]!=512748 or native["words"]!=9 or native["bytes"]!=63432:
        raise ValueError("Failed nine-word conservation audit")
    if bounded["syndromes_per_length"]!=1048576 or not regression["all_payload_and_timing_counters_equal"]:
        raise ValueError("Outer BCH or shared record output regression missing")
    negative=read("wp2-qc-observed-reject-xsim")
    witness=negative["cases"][0]
    if (negative["independent_awgn_capture"]!=consumed["wp2-qc-awgn.json"]
        or witness["xsim"]["frames"]!=14 or witness["xsim"]["accepted"]!=11
        or witness["pre_crc_wrong_bits"]!=3 or witness["crc_misses"] or negative["delivered_bit_mismatches"]):
        raise ValueError("Observed 1.65% AWGN rejection does not match its captured evidence")
    points=[]
    for p in sw["points"]:
        t=p["totals"]
        points.append({"target":p["target"],"frames":t["frames"],"rejected":t["rejected_frames"],
            "pre_crc_wrong_bits":t["known_application_errors"],"damaged_frames":t["corrupt_payload_frames_before_crc"],
            "crc_misses":t["crc_missed_corrupt_payload_frames"],"delivered_bits":t["delivered_application_bits"],
            "delivered_wrong_bits":t["delivered_application_errors"]})
    for p in low["points"]:
        if p["independently_seeded_superframes"]!=512 or p["totals"]["frames"]!=262144:
            raise ValueError("Independent working-point exposure is incomplete")
    def physical(r):
        m=r["metrics"];p=r["register_paths"]
        if m["route_errors"] or m["routable_nets"]!=m["routed_nets"]: raise ValueError("Incomplete route")
        counts=m["physical_counts_slr0_to_slr3"]
        if any(any(used[:3]) for used in counts.values()):
            raise ValueError("WP2 OOC escaped SLR3")
        return {"lut":m["lut"],"ff":m["ff"],"uram":m["uram"],"bram36":m["bram36_equivalent"],"dsp":m["dsp"],
                "internal_setup_ns":float(p["setup_slack_ns"]),"internal_hold_ns":float(p["hold_slack_ns"]),
                "global_wns_ns":m["wns_ns"],"global_whs_ns":m["whs_ns"],"route_errors":m["route_errors"],
                "routed_nets":m["routed_nets"],"drc_by_rule":m["drc_by_rule"],"critical_internal_setup":r.get("critical_internal_setup")}
    front=read("wp2-fifo-ooc")["metrics"]
    backend=physical(outer_route)
    base={"lut":front["lut"]+backend["lut"],"bram36":front["bram36_equivalent"]+backend["bram36"],
          "uram":front["uram"]+backend["uram"]}
    base_label="first parallel BCH route"
    local_outer_name="wp2-qc-parallel-payload-local"
    local_outer=None
    if all((ROOT/"results"/(local_outer_name+"-"+kind+".json")).is_file() for kind in ("xsim","ooc")):
        retest=read(local_outer_name+"-xsim")
        revised=physical(read(local_outer_name+"-ooc"))
        if (retest["cases"]!=outer["cases"] or retest["accepted_payload_bit_mismatches"]
            or any(retest["evidence_sha256"][key]!=outer["evidence_sha256"][key]
                   for key in ("parallel-constituents.mem","parallel-flags.mem","parallel-app.mem"))):
            raise ValueError("Parallel BCH rewrite changed inputs or bus handshakes")
        timing_ok=revised["internal_setup_ns"]>=.100 and revised["internal_hold_ns"]>=.020
        local_outer={"route":revised,"internal_timing_pass":timing_ok,"equal_scoreboards_and_handshakes":True}
        if timing_ok:
            base_label="timing-qualified localized parallel BCH"
            base={"lut":front["lut"]+revised["lut"],"bram36":front["bram36_equivalent"]+revised["bram36"],
                  "uram":front["uram"]+revised["uram"]}
    core=previous["qc_fallback_frozen_graph_service"]
    tiles=math.ceil(core["required_checks_per_tick"]/8)
    def candidate(name):
        r=read(name)
        if r["dsp"]!=0 or r["lanes"] not in (8,16,32): raise ValueError("Incomparable QC hardware")
        item={"name":name,**{k:r[k] for k in ("lut","bram36","uram","ff","lanes")}}
        if name.startswith("wp2-qc-forward-"):
            report=ROOT/"build"/name/"hierarchy.rpt"
            lane_luts=[]
            for line in report.read_text().splitlines():
                cells=[field.strip() for field in line.strip("|").split("|")]
                if len(cells)>3 and re.fullmatch(r"lifted\[\d+\]\.check_node",cells[0]):
                    lane_luts.append(int(cells[2].replace(",","")))
            if len(lane_luts)!=r["lanes"]:
                raise ValueError("Missing hierarchy rows for the actual check lanes")
            item["check_lane_luts_excluding_ram_wrapper"]=sum(lane_luts)
        return item
    local=[candidate(f"wp2-qc-tile-{m}-carry-synth") for m in ("fabric","block","ultra")]
    forward=[]
    for post,msg in product(("fabric","block","ultra"),("block","ultra")):
        for suffix in ("-bounded","-bounded-inferred"):
            forward.append(candidate(f"wp2-qc-forward-1-{post}-{msg}{suffix}-synth"))
    threshold=candidate("wp2-qc-forward-1-fabric-ultra-bounded-inferred-threshold-synth")
    forward.append(threshold)
    geometry=[list(map(lambda e:int(e.split(":")[0]),line.split()))
              for line in (ROOT/"results/wp2-qc-base.txt").read_text().splitlines() if line and not line.startswith("#")]
    degrees=[sum(c in row for row in geometry) for c in range(256)]
    post_bits_per_graph=sum((7*(degrees[col]+1)).bit_length()+1 for row in geometry for col in row)*256
    msg_bits_per_graph=len(geometry)*256*40
    per_direction=6*(post_bits_per_graph+msg_bits_per_graph)/previous["clock_budget_per_word"]
    plus_ram_ports=(200-base["uram"]+250-base["bram36"])*72
    fp=physical(full_route);throughput=full["application_gbps_at_nominal_clock"]
    check={"measured_full_fec_nominal_net_gbps_at_312_5_mhz":throughput,
        "zero_ingress_backpressure":native["input_stalls"]==0,"input_stall_cycles":native["input_stalls"],
        "full_fec_104g_xsim_pass":throughput>=104 and native["input_stalls"]==0 and full["application_bit_mismatches"]==0,
        "full_fec_folded_internal_timing_pass":fp["internal_setup_ns"]>=.100 and fp["internal_hold_ns"]>=.020,
        "full_fec_folded_resource_pass":fp["lut"]<=250000 and fp["dsp"]==0 and fp["bram36"]<=250 and fp["uram"]<=200,
        "parallel_outer_net_gbps":outer["cases"][0]["nominal_application_gbps"],
        "parallel_outer_zero_backpressure":outer["cases"][0]["native_counters"]["input_stalls"]==0,
        "digital_board":None,"optical_24h":None,"business_bitstream":None}
    output={"source":"Frozen-software AWGN, independent XSim scoreboards, native Vivado 2019.1 synthesis and SLR3 checks of routed checkpoints",
            "uncensored_1_65_percent_rtl_rejection":{"noise_seed":negative["noise_seed"],**witness},
            "operating_grid":points,"fresh_working_points":[{k:v for k,v in p.items() if k!="observations"} for p in low["points"]],
            "check_updates_per_clock_required":core["required_checks_per_tick"],"edge_updates_per_clock_required":core["required_edge_updates_per_tick"],
            "eight_lane_tile_count_ignoring_scheduling_bubbles":tiles,"peripherals_from_separate_routes":base,
            "measured_local_sram_tiles":local,"measured_forward_tiles":forward,
            "representative_layer":1,"perimeter_bch_selected":base_label,"localized_parallel_outer":local_outer,"optimistic_mixed_local_feedback_projection":choose_mix(tiles,local,base),
            "optimistic_mixed_fixed_rotation_forward_projection":choose_mix(tiles,forward,base),
            "estimated_architectures_exclude":"global scheduling, interlayer transport, word interleaver, timing replication and packing losses; fixed-rotation tiles at every width use layer 1; their replication has not been placed as a full design",
            "direct_posterior_and_compressed_messages_bits_per_direction_per_clock":per_direction,
            "remaining_hard_ram_ideal_72bit_sdp_per_direction_per_clock":plus_ram_ports,
            "folded_serial_route":physical(serial_route),"folded_nine_word_burst_route":fp,"parallel_outer_route":backend,
            "eight_check_fixed_rotation_route":physical(forward_route),
            "physical_resource_headroom_under_wp2_limits_for_folded_burst":{k:v-fp[k] for k,v in (("lut",250000),("uram",200),("bram36",250))},
            "end_to_end_gates":check,"wp2_released":check["full_fec_104g_xsim_pass"] and check["full_fec_folded_internal_timing_pass"] and check["full_fec_folded_resource_pass"],
            "independent_receiver_controls":serial["cases"][1]["frame_crc_seq_fec"],"inputs_sha256":consumed,
            "runner_sha256":digest(ROOT/"tools/wp2_qc_gate.py")}
    # A completed first cut can be audited while the timing repair is still
    # routing. A second audit imports both immutable runs once the repair lands.
    for registered,out_key in (("wp2-qc-burst-registered","registered_parity_full_receiver"),
                               ("wp2-qc-burst-banked","elastic_bank_full_receiver")):
        if all((ROOT/"results"/(registered+"-"+kind+".json")).is_file() for kind in ("xsim","ooc")):
            rerun=read(registered+"-xsim");reroute=physical(read(registered+"-ooc"))
            c=rerun["native_counters"]
            for k in ("llrs","info","words","frames","bytes"):
                if c[k]!=native[k]: raise ValueError("Registered check changed conservation: "+k)
            if full["word_noise_seeds"]!=rerun["word_noise_seeds"] or rerun["application_bit_mismatches"]!=0:
                raise ValueError("The timing repair changed the stimulus or application output")
            for f in ("burst-llr.mem","burst-info.mem","burst-app.mem"):
                if full["evidence_sha256"][f]!=rerun["evidence_sha256"][f]:
                    raise ValueError("Input or scoreboard changed between parity pipelines")
            rg=rerun["application_gbps_at_nominal_clock"]
            repaired={"route":reroute,"native_counters":c,"nominal_application_gbps":rg,
                "same_input_and_oracle":True,"register_timing_pass":reroute["internal_setup_ns"]>=.100 and reroute["internal_hold_ns"]>=.020,
                "resource_pass":reroute["lut"]<=250000 and reroute["dsp"]==0 and reroute["uram"]<=200 and reroute["bram36"]<=250,
                "net_104g_zero_backpressure_pass":rg>=104 and c["input_stalls"]==0}
            output[out_key]=repaired
            output["wp2_released"] |= all(repaired[k] for k in ("resource_pass","register_timing_pass","net_104g_zero_backpressure_pass"))
    wide=[]
    for lanes in (16,32):
        prefix=f"wp2-qc-forward-1-fabric-ultra-bounded-inferred-{lanes}lane"
        sim_name=prefix+"-xsim"
        if not (ROOT/"results"/(sim_name+".json")).is_file():
            continue
        sim=read(sim_name)
        if sim["checks"]!=16384 or sim["lanes"]!=lanes:
            raise ValueError("Incomplete wider fixed-rotation scoreboard")
        for fn in sorted((ROOT/"results").glob(f"wp2-qc-forward-1-*-bounded-inferred-{lanes}lane-synth.json")):
            wide.append(candidate(fn.stem))
    if wide:
        output["wide_fixed_rotations"]=wide
        output["optimistic_mixed_width_projection"]=choose_mix(tiles,forward+wide,base)
    pass_name="wp2-qc-pass-budget"
    if wide and (ROOT/"results"/(pass_name+".json")).is_file():
        passes=read(pass_name)
        if passes["six_pass_reference_sha256"]!=consumed["wp2-qc-awgn.json"]:
            raise ValueError("Iteration study belongs to a different input population")
        joined=[]
        for n in (5,6,7):
            demand=core["required_checks_per_tick"]*n/6
            rows=points if n==6 else [dict(target=p["target"],frames=p["totals"]["frames"],rejected=p["totals"]["rejected_frames"],
                     pre_crc_wrong_bits=p["totals"]["known_application_errors"],delivered_wrong_bits=p["totals"]["delivered_application_errors"])
                     for p in passes["points"] if p["max_passes"]==n]
            joined.append(dict(passes=n,required_checks_per_clock=demand,paired_awgn=rows,
                               optimistic_projection=choose_mix(math.ceil(demand/8),forward+wide,base)))
        output["paired_worst_iteration_tradeoff"]=joined
        arithmetic=min(forward+wide,key=lambda t:t["check_lane_luts_excluding_ram_wrapper"]/t["lanes"])
        per_check=arithmetic["check_lane_luts_excluding_ram_wrapper"]/arithmetic["lanes"]
        output["same_arithmetic_with_ideal_zero_cost_storage"]={
            "representative_layer":1,"best_observed_lut_per_simultaneous_check":per_check,
            "source":arithmetic["name"],"hierarchical_lut_sum":arithmetic["check_lane_luts_excluding_ram_wrapper"],
            "source_lanes":arithmetic["lanes"],
            "fractional_checks_per_clock_plus_perimeter_lut":{str(v["passes"]):math.ceil(
                 per_check*v["required_checks_per_clock"]+base["lut"]) for v in joined},
            "scope":"observed lane arithmetic only, no charge for posterior or message RAM, interlayer transport or scheduler"}

    if (ROOT/"results/wp2-qc-seven-pass-xsim.json").is_file():
        seven=read("wp2-qc-seven-pass-xsim")
        observed=seven["cases"][0]
        if (seven["noise_seed"]!=negative["noise_seed"]
            or seven["independent_awgn_capture"]!=consumed.get("wp2-qc-pass-budget.json")
            or seven["evidence_sha256"]["llr.mem"]!=negative["evidence_sha256"]["llr.mem"]
            or observed["xsim"]["accepted"]!=14 or observed["xsim"]["bytes"]!=14*3524
            or observed["word_status_iterations"][5]!=[1,7] or observed["pre_crc_wrong_bits"]
            or seven["delivered_bit_mismatches"]):
            raise ValueError("Seventh pass did not recover the same uncensored received LLR window")
        output["seven_pass_same_awgn_llrs_rtl"]={"noise_seed":seven["noise_seed"],**observed}
    if (ROOT/"results/wp2-qc-normalization.json").is_file():
        gains=read("wp2-qc-normalization")
        if gains["six_pass_reference_sha256"]!=consumed["wp2-qc-awgn.json"]:
            raise ValueError("Normalization sweep belongs to a different population")
        output["five_pass_gain_trials"]=[{k:v for k,v in p.items() if k!="observations"} for p in gains["points"]]
    if (ROOT/"results/wp2-fifo-banked-xsim.json").is_file():
        fifo=read("wp2-fifo-banked-xsim")
        if fifo["symbol_mismatches"] or fifo["same_address_collisions"]:
            raise ValueError("Elastic RAM pipeline changed FIFO behavior")
        output["elastic_input_fifo_stall_regression"]=fifo["counters"]
    path=ROOT/"results/wp2-qc-gate.json";tmp=path.with_suffix(".tmp")
    tmp.write_bytes((json.dumps(output,indent=2)+"\n").encode());tmp.replace(path)
    print("QC release",output["wp2_released"],"net",throughput,
          "forward estimate",output["optimistic_mixed_fixed_rotation_forward_projection"],flush=True)


if __name__=="__main__":
    main()

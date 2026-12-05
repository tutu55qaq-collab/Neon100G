"""Verify the independent WP2 evidence and evaluate the approved hardware and error-rate gates."""
import json
import math
from common import ROOT,digest
from wp2_locator import field,multiply


def event_count(observations, field):
    """Per-superframe event frequency and exact one-sided binomial 95% upper limit."""
    trials=len(observations)
    events=sum(bool(row[field]) for row in observations)
    upper=None
    if trials and not events:
        upper=-math.expm1(math.log(.05)/trials)
    elif events==trials and trials:
        upper=1.
    elif trials:
        # Invert P(X <= events) = 0.05. Log terms also work when P(X=0) underflows.
        log_combinations=[math.lgamma(trials+1)-math.lgamma(k+1)-math.lgamma(trials-k+1) for k in range(events+1)]
        lo,hi=0.,1.
        for _ in range(55):
            p=(lo+hi)/2
            terms=[c+k*math.log(p)+(trials-k)*math.log1p(-p) for k,c in enumerate(log_combinations)]
            peak=max(terms)
            log_cdf=peak+math.log(sum(math.exp(t-peak) for t in terms))
            if log_cdf>math.log(.05): lo=p
            else: hi=p
        upper=hi
    return {"events":events,"superframes":trials,"one_sided_95pct_upper_assuming_iid_superframes":upper}


def row_syndrome_geometry(received):
    """Measure the full binary rank without the hardware's early rank-eight rejection."""
    if len(received)!=65536 or max(received)>1:
        raise ValueError("Expected an unpacked product word")
    tags=[0x10000|(multiply(multiply(x,x),x)<<8)|x for x in field()]+[0x10000]
    basis=[0]*17
    def residual(value):
        for pivot in reversed(range(17)):
            if value & (1<<pivot): value^=basis[pivot]
        return value
    failed=0
    for row in range(256):
        syndrome=0
        for bit,tag in zip(received[256*row:256*(row+1)],tags):
            if bit: syndrome^=tag
        failed+=bool(syndrome)
        value=residual(syndrome)
        if value: basis[value.bit_length()-1]=value
    return {"nonzero_rows":failed,"rank":sum(bool(v) for v in basis),
            "physical_coordinates_in_span":sum(residual(tag)==0 for tag in tags)}


def spatial_hierarchy(result_name):
    report=ROOT/"build"/result_name/"spatial-hierarchy.rpt"
    modules={}
    for line in report.read_text(errors="replace").splitlines():
        if line.startswith("|   ") and not line.startswith("|    "):
            columns=[c.strip() for c in line.split("|")]
            if len(columns)>4 and columns[3].isdigit(): modules[columns[1]]=int(columns[3])
    feedback=sum(v for k,v in modules.items() if k.startswith("reduce_node[") or k=="ranked_reduction.reduction")
    ordering=sum(v for k,v in modules.items() if k=="order" or k.endswith(".order"))
    if not feedback or not ordering or "align_pair" not in modules:
        raise ValueError("Missing synthesized soft-datapath hierarchy: "+result_name)
    return {"rival_selection_lut":feedback,"weak_coordinate_selection_lut":ordering,
            "align_pair_hierarchy_lut":modules["align_pair"],
            "pair_instances_hierarchy_lut":sum(v for k,v in modules.items() if k.startswith("pair_lane["))}


def main():
    names=("wp1-release","wp2-operating-ber","wp2-operating-ber-extended","wp2-release-awgn","wp2-distance-witness",
           "wp2-crc-controls","wp2-fifo-ooc","wp2-pair-xsim","wp2-pair-ooc","wp2-store-registered-xsim",
           "wp2-store-registered-ooc","wp2-soft-word-flat-xsim","wp2-soft-rx-xsim","wp2-soft-rx-ooc",
           "wp2-spatial-3-synth","wp2-spatial-6-synth","wp2-spatial-6-xsim","wp2-spatial-6-bounded-xsim",
           "wp2-spatial-6-bounded-synth","wp2-stall-replay","wp2-span-xsim","wp2-span-word-xsim","wp2-span-ooc",
           "wp2-span-pipe-xsim","wp2-span-pipe-word-xsim","wp2-span-pipe-ooc","wp2-span-awgn",
           "wp2-stall-holdout","wp2-span-pipe-holdout-xsim","wp2-spatial-6-ranked-xsim","wp2-spatial-6-ranked-synth",
           "wp2-frame-crc-xsim","wp2-frame-crc-ooc","wp2-span-awgn-range","wp2-weak-hist-xsim",
           "wp2-weak-hist-synth","wp2-spatial-6-hist-xsim","wp2-window-xsim","wp2-frame-crc-window-xsim",
           "wp2-span-local-xsim","wp2-span-local-holdout-xsim","wp2-span-local-ooc","wp2-spatial-6-hist-synth",
           "wp2-four-round-stream-xsim","wp2-frame-crc-four-round-xsim","wp2-payload-xsim","wp2-payload-ooc",
           "wp2-receiver-xsim","wp2-receiver-ooc","wp2-fifo-xsim","wp2-soft-component-xsim",
           "wp2-soft-word-xsim","wp2-spatial-3-xsim","wp2-spatial-5-xsim","wp2-crc-collision-xsim",
           "wp2-paired-payload-xsim","wp2-paired-payload-ooc","wp2-paired-receiver-xsim","wp2-paired-receiver-ooc",
           "wp2-varied-awgn","wp2-frame-crc-varied-xsim","wp2-full-superframe-xsim","wp2-paired-crc-collision-xsim",
           "wp2-varied-windows-xsim")
    missing=[name for name in names if not (ROOT/"results"/(name+".json")).is_file()]
    if missing:
        raise SystemExit("WP2 verification is pending these measurements: "+", ".join(missing))
    records={}; hashes={}
    for name in names:
        path=ROOT/"results"/(name+".json")
        data=json.loads(path.read_bytes());hashes[path.name]=digest(path)
        for f,sha in data.get("evidence_sha256",{}).items():
            if digest(ROOT/"build"/name/f)!=sha: raise ValueError("Native evidence mismatch: "+name+"/"+f)
        if data.get("evidence_sha256"):
            for f,sha in data["inputs_sha256"].items():
                if digest(ROOT/"build"/name/f)!=sha: raise ValueError("Archived input mismatch: "+name+"/"+f)
        records[name]=data
    fifo=records["wp2-fifo-ooc"]["metrics"]
    sm=records["wp2-store-registered-ooc"]["metrics"]
    sp=records["wp2-store-registered-ooc"]["register_paths"]
    stream=records["wp2-soft-rx-xsim"]; count=stream["counters"]
    baseline_impl=records["wp2-soft-rx-ooc"]
    single=records["wp2-receiver-ooc"]
    impl=records["wp2-paired-receiver-ooc"];m=impl["metrics"];paths=impl["register_paths"]
    terminal=records["wp2-receiver-xsim"]
    collision=records["wp2-crc-collision-xsim"]
    paired_collision=records["wp2-paired-crc-collision-xsim"]
    paired=records["wp2-paired-receiver-xsim"]
    fast_output=records["wp2-paired-payload-xsim"]
    complete_superframe=records["wp2-full-superframe-xsim"]
    varied_windows=records["wp2-varied-windows-xsim"]
    for physical,simulations in ((single,[terminal,collision]),(impl,[paired,complete_superframe,paired_collision,varied_windows]),(records["wp2-paired-payload-ooc"],[fast_output])):
        for f,sha in physical["inputs_sha256"].items():
            if f.startswith("rtl/") and (any(sim["inputs_sha256"].get(f)!=sha for sim in simulations) or digest(ROOT/f)!=sha):
                raise ValueError("Simulation/implementation RTL mismatch: "+f)
    if [c["delivered_bit_errors_by_frame"] for c in collision["cases"]]!=[[0,0],[15,0],[15,0]]:
        raise ValueError("Directed CRC-undetected error did not traverse the complete receiver")
    if paired_collision["cases"]!=collision["cases"] or any(
        paired_collision["evidence_sha256"][f]!=collision["evidence_sha256"][f]
        for f in ("payload-input.txt","transmitted-records.bin","alternate-records.bin")):
        raise ValueError("Full receiver revisions did not exercise the same directed CRC miss")
    selected=records["wp2-soft-word-flat-xsim"]
    rate=31.25*3524*8/8448
    app_per_word=512*3524*8/255
    pair_issues_per_word=4*2*256*(64//2)
    modeled=app_per_word*.3125/selected["counters"]["no_stall_four"]
    xsim_net=(stream["terminal_software_crc_from_rtl_capture"]["valid_delivered"]*3524*8*.3125/count["ticks"])
    continuous=records["wp2-four-round-stream-xsim"]["counters"]
    passing_frames=records["wp2-frame-crc-four-round-xsim"]["corpus"]["consecutive four rounds"]
    if continuous["accepted"]!=6 or continuous["output_backpressure"] or passing_frames["accepted"]!=12 or passing_frames["wrong_bits"]:
        raise ValueError("Incomplete sustained four-round positive control")
    continuous_net=passing_frames["accepted"]*3524*8*.3125/continuous["ticks"]
    port=paired["native_counters"][2];port_gbps=port["bytes"]*8*.3125/port["ticks"]
    if port["bytes"]!=12*3524 or port["rejected"] or port["out_stalls"] or paired["accepted_payload_bit_mismatches"]:
        raise ValueError("Incomplete positive application-port throughput measurement")
    whole=fast_output["native_counters"][-1]
    if (whole["delivered"],whole["bytes"],whole["rejected"],whole["in_stalls"],whole["out_stalls"])!=(512,512*3524,0,0,0):
        raise ValueError("Two-row post-decoder output did not sustain a complete superframe")
    mixed=complete_superframe["native_counters"]
    if (complete_superframe["verified_decoded_words"],complete_superframe["clean_bypass_words"],
        complete_superframe["four_round_word_indices"],complete_superframe["coded_bits"],
        complete_superframe["application_bits_compared"],complete_superframe["application_bit_errors"])!=(
            255,253,[0,253],255*65536,512*3524*8,0):
        raise ValueError("Incomplete word or bit coverage at the full receiver boundary")
    if (mixed["frames"],mixed["delivered"],mixed["bytes"],mixed["rejected"],mixed["out_stalls"])!=(512,512,512*3524,0,0):
        raise ValueError("Incomplete full-superframe application transfer")
    if complete_superframe["independent_transmitter_manifest_sha256"]!=hashes["wp2-paired-payload-xsim.json"]:
        raise ValueError("Full-superframe test and independent transmitter records differ")
    spatial=records["wp2-spatial-6-synth"]
    bounded=records["wp2-spatial-6-bounded-synth"]
    ranked=records["wp2-spatial-6-ranked-synth"]
    histogram=records["wp2-spatial-6-hist-synth"]
    resident=records["wp1-release"]
    if not resident["released"] or not resident["selected_rtl_matches_worktree"] or stream["candidate_schedule"]!=[64]*4:
        raise ValueError("Architecture selection mismatch")
    if records["wp2-store-registered-xsim"]["packed_bits_per_direction_per_tick"]!=13*256*8:
        raise ValueError("Storage lane service mismatch")
    for domain in ("ff_to_memory","memory_to_ff"):
        if not all(sp.get(domain+"_"+k) for k in ("setup_start","setup_end","hold_start","hold_end")):
            raise ValueError("Missing physical memory timing endpoints")
    stats=records["wp2-operating-ber"]["totals"]
    extension=records["wp2-operating-ber-extended"]["totals"][0]
    span=records["wp2-span-awgn"]
    sweep=[r["aggregate"] for r in records["wp2-span-awgn-range"]["points"]]
    quantized_points=[]
    for target,rows in [(r["target"],r["seeds"]) for r in records["wp2-span-awgn-range"]["points"]]+[(.017,span["fresh_seeds"])]:
        bits=sum(r["coded_bits"] for r in rows)
        quantized_points.append({"target":target,"coded_bits":bits,
                                 "pre_quantization_ber":sum(r["hard_errors_before_quantization"] for r in rows)/bits,
                                 "quantized_llr_sign_ber":sum(r["hard_errors_after_quantization"] for r in rows)/bits})
    varied=records["wp2-varied-awgn"]
    observations=[dict(zip(varied["columns"],r)) for r in varied["observations"]]
    known_seeds={r["seed"] for r in span["fresh_seeds"]}
    known_seeds.update(r["seed"] for p in records["wp2-span-awgn-range"]["points"] for r in p["seeds"])
    noise={r["noise_seed"] for r in observations}
    payloads={r["payload_seed"] for r in observations}
    if len(observations)!=1024 or len(noise)!=1024 or len(payloads)!=1024 or (noise & (known_seeds|payloads)):
        raise ValueError("Repeated or overlapping extended holdout seeds")
    for column in varied["columns"][2:]:
        if varied["totals"][column]!=sum(r[column] for r in observations): raise ValueError("Incorrect varied AWGN total: "+column)
    for row in observations:
        row["rejected_frames"]=row["frames"]-row["delivered_frames"]
    damaged=[row for row in observations if row["corrupt_payload_frames_before_crc"]]
    superframe_stats={key:event_count(observations,key) for key in (
        "known_application_errors","rejected_frames","crc_missed_corrupt_payload_frames","delivered_application_errors")}
    superframe_stats["any_crc_miss_given_any_corrupt_payload"]=event_count(damaged,"crc_missed_corrupt_payload_frames")
    varied_crc=records["wp2-frame-crc-varied-xsim"]
    if varied_crc["awgn_decoder_inputs_sha256"].get("wp2-varied-awgn.json")!=hashes["wp2-varied-awgn.json"]:
        raise ValueError("The native CRC replay does not match the published independent AWGN population")
    varied_hw=varied_crc["observed_native_counters"]
    for rtl,software in (("wrong_bits","known_application_errors"),("rejected","rejected_frames"),("crc_misses","crc_missed_corrupt_payload_frames"),("delivered_wrong_bits","delivered_application_errors")):
        if varied_hw[rtl]!=varied["totals"][software]: raise ValueError("Extended holdout native CRC mismatch")
    if varied_windows["population_sha256"]!=hashes["wp2-varied-awgn.json"] or any(
        varied["totals"][key]!=value for key,value in varied_windows["unique_frame_counters"].items()):
        raise ValueError("Full receiver disagrees with the varied AWGN errors or rejections")
    failed_count=varied["totals"]["invalid_words"]+varied["totals"]["undetected_wrong_words"]
    if len({(w["noise_seed"],w["affected_word"]) for w in varied_windows["windows"]})!=failed_count:
        raise ValueError("Incomplete native replay of naturally failed or wrongly decoded words")
    for row in [*stats,extension,span["original_population"],span["fresh_holdout"],*sweep,varied["totals"]]:
        if row["delivered_frames"]+row["rejected_frames"]!=row["frames"] or row["crc_missed_corrupt_payload_frames"]>row["corrupt_payload_frames_before_crc"]:
            raise ValueError("Inconsistent error accounting")
    ex=records["wp2-stall-replay"]["words"]; hold=records["wp2-stall-holdout"]["words"]
    for dataset,items,simname in (("wp2-stall-replay",ex,"wp2-span-pipe-word-xsim"),
                                  ("wp2-stall-holdout",hold,"wp2-span-pipe-holdout-xsim")):
        for item in items:
            for filename,sha in item["capture_sha256"].items():
                if digest(ROOT/"build"/dataset/filename)!=sha: raise ValueError("Altered word capture: "+filename)
        sim=records[simname]
        if sim["checked_bits"]!=65536*len(items) or sim["span_accepted"]!=sum(r["halves"][-1]["span_rows_valid"] for r in items):
            raise ValueError("Software and native post-pass disagree")
    rejected_geometries={}
    for item in hold:
        if not item["halves"][-1]["span_rows_valid"]:
            stem=str(item["seed"])+"-"+item["word"]
            raw=(ROOT/"build/wp2-stall-holdout"/(stem+".hard")).read_bytes()
            rejected_geometries[stem]=row_syndrome_geometry(raw)
    crc_hw=records["wp2-frame-crc-xsim"]
    frame_totals=crc_hw["corpus"]
    for sample in span["fresh_seeds"]:
        if sample["attempted"]:
            frame=frame_totals["AWGN "+str(sample["seed"])]
            if (frame["accepted"],frame["wrong_bits"],frame["crc_misses"],frame["delivered_wrong_bits"])!=(
                    sample["delivered_frames"],sample["known_application_errors"],sample["crc_missed_corrupt_payload_frames"],
                    sample["delivered_application_errors"]):
                raise ValueError("Hardware CRC disagrees on an independent AWGN seed")
    directed=frame_totals["directed controls"]
    if directed["crc_misses"]!=2 or directed["delivered_wrong_bits"]!=15: raise ValueError("CRC miss control failed")
    window=records["wp2-window-xsim"]
    window_crc=records["wp2-frame-crc-window-xsim"]
    if window["counters"]["checked_info_bits"]!=6*239**2: raise ValueError("Incomplete end-to-end window")
    for row in window["windows"]:
        frame=window_crc["corpus"]["native AWGN "+str(row["seed"])]
        if frame["frames"]!=row["frames"] or frame["accepted"]!=row["fec_accepted_frames"]:
            raise ValueError("End-to-end record count mismatch")
    for key in ("wrong_bits","rejected","crc_misses","delivered_wrong_bits"):
        native_total=sum(r[key] for r in window_crc["corpus"].values())
        software_total=sum(r[key] for k,r in frame_totals.items() if k.startswith("AWGN "))
        if native_total!=software_total: raise ValueError("Missing an affected record in native windows: "+key)
    ranked_sim=records["wp2-spatial-6-ranked-xsim"]
    if ranked_sim["checked_llrs"]!=73728 or ranked_sim["exhaustive_soft_vote_cases"]!=205320:
        raise ValueError("Incomplete ranked soft-output comparison")
    if records["wp2-spatial-6-hist-xsim"]["checked_llrs"]!=73728 or records["wp2-weak-hist-xsim"]["ordered_positions"]!=15360:
        raise ValueError("Incomplete weak-coordinate replacement comparison")
    budget={"lut":250000,"dsp":0,"uram":200,"bram36":250,"internal_setup_ns":.100,"internal_hold_ns":.020}
    slr3_capacity={"lut":432000,"ff":864000,"dsp":3072,"uram":320,"bram36_equivalent":672}
    remaining={key:value-m[key] for key,value in slr3_capacity.items()}
    selected_group=next(item for item in resident["candidate_history"] if item["label"]==resident["selected"])
    hw={"complete_receiver_lut":m["lut"]<=budget["lut"],"complete_receiver_dsp":m["dsp"]==0,
        "complete_receiver_uram":m["uram"]<=200,"complete_receiver_bram36":m["bram36_equivalent"]<=250,
        "complete_receiver_setup":float(paths["setup_slack_ns"])>=.100,
        "complete_receiver_hold":float(paths["hold_slack_ns"])>=.020,
        "complete_receiver_nets":m["routed_nets"]==m["routable_nets"] and m["route_errors"]==0,
        "complete_receiver_in_slr3":all(loc==[0,0,0,m[key]] for key,loc in m["physical_counts_slr0_to_slr3"].items()),
        "sustained_four_round_service_104_gbps":port_gbps>=104,
        "continuous_four_round_input_without_backpressure":port["in_stalls"]==0}
    out={"source":"Independent software, native XSim, native OOC synthesis and SLR3 P&R, separated by field",
         "selected_code":"eBCH(256,239)^2","candidate_schedule":[64]*4,"wp1_released":True,"hardware_limits":budget,
         "protocol_net_gbps":rate,"serial_no_output_stall_four_round_cycles":selected["counters"]["no_stall_four"],
         "four_round_candidate_pair_issues_per_word":pair_issues_per_word,
         "one_pair_per_clock_ideal_issue_only_gbps":app_per_word*.3125/pair_issues_per_word,
         "minimum_integer_pairs_per_tick_at_104_gbps":math.ceil(104*pair_issues_per_word/(app_per_word*.3125)),
         "serial_nominal_clock_four_round_application_gbps":modeled,"fifo_to_word_xsim_counters":count,
         "five_word_fixture_gbps_including_directed_reject":xsim_net,
         "continuous_six_valid_four_round_counters":continuous,"complete_valid_records_in_positive_control":passing_frames,
         "six_valid_four_round_finite_window_application_gbps_at_nominal_clock":continuous_net,
         "terminal_crc_source":"Registered RTL checker, two-bank release and byte-enabled payload in a single full-receiver XSim",
         "application_port_native_cases":paired["native_counters"],"application_port_net_gbps_at_nominal_clock":port_gbps,
         "complete_receiver_mixed_superframe_counters":mixed,
         "complete_receiver_mixed_superframe_nominal_gbps":complete_superframe["nominal_gbps_for_this_mixed_iteration_population"],
         "complete_receiver_mixed_superframe_four_round_words":complete_superframe["four_round_word_indices"],
         "measured_full_receiver_top":impl["top"],"measured_full_receiver_postpass":"eight stages, local column verification",
         "single_row_receiver_native_cases":terminal["counters"],
         "single_row_receiver_routed_metrics":single["metrics"],"single_row_receiver_routed_paths":single["register_paths"],
         "two_row_output_only_superframe_native_counters":whole,
         "two_row_output_only_superframe_nominal_gbps":fast_output["full_superframe_nominal_net_gbps"],
         "two_row_output_only_routed_metrics":records["wp2-paired-payload-ooc"]["metrics"],
         "two_row_output_only_routed_paths":records["wp2-paired-payload-ooc"]["register_paths"],
         "directed_crc_undetected_application_port_controls_excluded_from_awgn":paired_collision["cases"],
         "complete_receiver_routed_metrics":m,"complete_receiver_register_paths":paths,
         "complete_receiver_critical_internal_setup":impl["critical_internal_setup"],
         "slr3_capacity":slr3_capacity,"slr3_remaining_after_actual_folded_receiver_only":remaining,
         "slr3_projected_after_folded_receiver_two_equalizers_and_reserves":{
             "lut":remaining["lut"]-2*selected_group["lut"]-35000,
             "ff":remaining["ff"]-2*selected_group["ff"],"dsp":remaining["dsp"]-2*selected_group["dsp"]-246,
             "uram":remaining["uram"]-128-16,"bram36_equivalent":remaining["bram36_equivalent"]},
         "soft_datapath_routed_metrics":baseline_impl["metrics"],"soft_datapath_register_paths":baseline_impl["register_paths"],
         "native_spatial_64_single_component_synth_lut":spatial["lut"],
         "thirteen_independent_spatial_components_lut_projection":13*spatial["lut"],
         "bounded_vote_64_single_component_synth_lut":bounded["lut"],
         "thirteen_bounded_components_lut_projection":13*bounded["lut"],
         "ranked_64_single_component_synth_lut":ranked["lut"],
         "thirteen_ranked_components_lut_projection":13*ranked["lut"],
         "histogram_weak_selector_only_lut":records["wp2-weak-hist-synth"]["lut"],
         "histogram_ranked_64_single_component_synth_lut":histogram["lut"],
         "thirteen_histogram_ranked_components_lut_projection":13*histogram["lut"],
         "best_tested_thirteen_component_lut_projection":13*min(x["lut"] for x in (spatial,bounded,ranked,histogram)),
         "spatial_single_component_synth_hierarchy":{key:spatial_hierarchy(key) for key in (
             "wp2-spatial-6-synth","wp2-spatial-6-bounded-synth","wp2-spatial-6-ranked-synth","wp2-spatial-6-hist-synth")},
         "max_lut_per_component_after_front_and_transpose":(250000-fifo["lut"]-sm["lut"])//13,
         "projection_includes_storage_or_integration":False,"transpose_registered_uram":sm["uram"],
         "transpose_registered_bram36":sm["bram36_equivalent"],"transpose_registered_paths":sp,
         "front_plus_transpose_uram":sm["uram"]+fifo["uram"],"front_plus_transpose_bram36":sm["bram36_equivalent"]+fifo["bram36_equivalent"],
         "slr3_uram_after_front_transpose_and_128_output":320-sm["uram"]-fifo["uram"]-128,
         "hardware_gate_checks":hw,"hardware_gate_passed":all(hw.values()),"awgn_same_input_schedules":stats,
         "selected_schedule_extended_awgn":extension,"row_subspace_postpass_software":span["fresh_holdout"],
         "additional_frozen_decoder_awgn_points":sweep,
         "channel_hard_ber_before_and_after_quantization":quantized_points,
         "varied_noise_and_payload_1p70_awgn_totals":varied["totals"],
         "varied_awgn_superframes_with_at_least_one_event":superframe_stats,
         "varied_awgn_native_aligned_crc_records":varied_hw,
         "varied_awgn_full_receiver_natural_windows":varied_windows["windows"],
         "varied_awgn_full_receiver_unique_frame_counts":varied_windows["unique_frame_counters"],
         "rejected_holdout_word_full_syndrome_geometry":rejected_geometries,
         "postpass_natural_word_xsim":records["wp2-span-word-xsim"]["words"],
         "postpass_standalone_routed_register_paths":records["wp2-span-ooc"]["register_paths"],
         "pipelined_postpass_natural_word_xsim":records["wp2-span-pipe-word-xsim"]["words"],
         "pipelined_postpass_routed_metrics":records["wp2-span-pipe-ooc"]["metrics"],
         "pipelined_postpass_routed_register_paths":records["wp2-span-pipe-ooc"]["register_paths"],
         "local_column_verify_routed_metrics":records["wp2-span-local-ooc"]["metrics"],
         "local_column_verify_routed_paths":records["wp2-span-local-ooc"]["register_paths"],
         "independent_postpass_xsim":{k:v for k,v in records["wp2-span-pipe-holdout-xsim"].items() if "sha256" not in k},
         "frame_crc_native_corpora":frame_totals,"frame_crc_native_counters":crc_hw["observed_native_counters"],
         "native_llr_to_cross_word_crc_windows":window["windows"],"native_llr_to_cross_word_crc_counts":window_crc["corpus"],
         "aligned_frame_crc_standalone_routed_metrics":records["wp2-frame-crc-ooc"]["metrics"],
         "aligned_frame_crc_standalone_routed_paths":records["wp2-frame-crc-ooc"]["register_paths"],
         "payload_packer_crc_commit_routed_metrics":records["wp2-payload-ooc"]["metrics"],
         "payload_packer_crc_commit_routed_paths":records["wp2-payload-ooc"]["register_paths"],
         "postpass_in_baseline_front_to_word_checkpoint":False,"postpass_and_payload_in_complete_receiver_checkpoint":True,
         "pre_crc_payload_ber_below_1e_minus_15_established":False,"delivered_ber_below_1e_minus_15_established":False,
         "crc_miss_observations_are_separate_from_rejection":True,
         "unconditional_raw_payload_errors_fresh_1p70":span["fresh_holdout"]["known_application_errors"],
         "crc_undetected_corrupt_frames_fresh_1p70":span["fresh_holdout"]["crc_missed_corrupt_payload_frames"],
         "signed_rejection_rate_limit":None,
         "board_bitstream":None,"digital_board_measurement":None,"optical_measurement":None,"sha256":hashes,
         "gate_script_sha256":digest(ROOT/"tools/wp2_release.py")}
    out["wp3_to_wp5_gate_released"]=out["hardware_gate_passed"] and out["delivered_ber_below_1e_minus_15_established"]
    (ROOT/"results/wp2-release.json").write_bytes((json.dumps(out,indent=2)+"\n").encode())
    print("Hardware gate",out["hardware_gate_passed"],"folded Gb/s",modeled,"spatial LUT/SLR budget",13*spatial["lut"],250000)


if __name__=="__main__":
    main()

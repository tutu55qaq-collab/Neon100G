"""Apply the pruned TPC accuracy and FPGA stop-loss criteria to actual per-width implementations."""
import json
import math
from common import ROOT,digest


def main():
    inputs={}
    priorities=0
    for width in (4,5,6):
        for subset in range(1<<width):
            for outside in range(3):
                expected=min(m for m in range(1<<width) if (m^subset).bit_count()+outside<=2)
                key=subset
                for _ in range(2-outside):
                    if key: key^=1<<(key.bit_length()-1)
                if key!=expected: raise ValueError("Canonical candidate priority is unstable")
                priorities+=1
    def result(name):
        p=ROOT/"results"/(name+".json");r=json.loads(p.read_bytes());inputs[p.name]=digest(p)
        for f,h in r.get("evidence_sha256",{}).items():
            if digest(ROOT/"build"/name/f)!=h: raise ValueError("Changed native evidence: "+name+"/"+f)
        return r
    costs={}
    for n in (64,32,16,1):
        hw=result(f"wp2-top4-{n}-synth");sim=result(f"wp2-top4-{n}-xsim")
        for f,h in hw["inputs_sha256"].items():
            if f.startswith("rtl/") and (sim["inputs_sha256"].get(f)!=h or digest(ROOT/f)!=h):
                raise ValueError("Different RTL at hardware and software comparison: "+f)
        if sim["components"]!=768 or sim["checked_hard_bits"]!=196608: raise ValueError("Missing component comparison")
        costs[n]={k:hw[k] for k in ("lut","ff","dsp","uram","bram36")}
    perimeter={k:result(k)["metrics"] for k in (
        "wp2-fifo-ooc","wp2-store-registered-ooc","wp2-span-local-ooc","wp2-paired-payload-ooc")}
    blocks={k:m["lut"] for k,m in perimeter.items()}
    independent_resource_sum={k:sum(m[k] for m in perimeter.values()) for k in ("lut","ff","dsp","uram","bram36_equivalent")}
    peripheral=sum(blocks.values())
    sw=result("wp2-top4-awgn")
    avg_payload=512*3524*8/255
    target_clock_budget=avg_payload*.3125/104
    per_half=256/target_clock_budget
    options=[]
    waterfall=[]
    for schedule in ("64-64-16-1","64-32-16-1"):
        widths=list(map(int,schedule.split("-")))
        measured=sum(costs[n]["lut"] for n in widths)
        points=sorted((p for p in sw["points"] if p["schedule"]==schedule),key=lambda p:p["target"])
        lower_ok=True
        for p in points:
            t=p["totals"]
            if p["target"] in (.016,.0165):
                if t["frames"]!=32768: raise ValueError("Missing prescribed 32,768-frame population")
                lower_ok &= t["rejected_frames"]==0 and t["known_application_errors"]==0
            if p["target"]==.017 and t["frames"]!=65536: raise ValueError("Missing prescribed 65,536-frame population")
            waterfall.append({"schedule":schedule,"target":p["target"],"actual_pre_quantization_ber":t["hard_errors_before_quantization"]/t["coded_bits"],
                              "actual_llr_sign_ber":t["hard_errors_after_quantization"]/t["coded_bits"],
                              "frames":t["frames"],"rejected":t["rejected_frames"],"pre_crc_errors":t["known_application_errors"],
                              "input_application_bits":t["application_bits"],"crc_misses":t["crc_missed_corrupt_payload_frames"],
                              "damaged_frames":t["corrupt_payload_frames_before_crc"],"delivered_wrong_bits":t["delivered_application_errors"],
                              "delivered_bits":t["delivered_application_bits"],"paired_baseline_rejected":p["baseline_rejected"],
                              "superframes_with_more_rejects":p["superframes_with_more_rejects"],"superframes_with_fewer_rejects":p["superframes_with_fewer_rejects"]})
        optimistic=peripheral+2*per_half*measured
        dedicated=peripheral+2*math.ceil(per_half)*measured
        options.append({"schedule":schedule,"passes_1p60_and_1p65_zero_errors_zero_rejects":lower_ok,
                        "optimistic_fully_shared_lut_projection":optimistic,"eight_dedicated_half_rounds_lut_projection":dedicated,
                        "within_single_chase64_32000_lut":costs[64]["lut"]<=32000,"within_250000_lut_even_with_fractional_sharing":optimistic<=250000,
                        "over_260000_lut_even_with_fractional_sharing":optimistic>260000})
    stopped=all(o["over_260000_lut_even_with_fractional_sharing"] for o in options)
    graph_file=ROOT/"results/wp2-qc-base.txt"
    degrees=[len(row.split()) for row in graph_file.read_text().splitlines() if row and not row.startswith("#")]
    qc_checks=6*256*len(degrees)
    qc_edges=6*256*sum(degrees)
    slopes=[]
    for schedule in ("64-64-16-1","64-32-16-1"):
        rows=[r for r in waterfall if r["schedule"]==schedule]
        for lo,hi in zip(rows,rows[1:]):
            if not lo["rejected"] or not hi["rejected"]: continue
            decades=math.log10((hi["rejected"]/hi["frames"])/(lo["rejected"]/lo["frames"]))
            delta_pp=100*(hi["actual_pre_quantization_ber"]-lo["actual_pre_quantization_ber"])
            raw_slope=None
            if lo["pre_crc_errors"] and hi["pre_crc_errors"]:
                raw_slope=math.log10((hi["pre_crc_errors"]/hi["input_application_bits"])/
                                     (lo["pre_crc_errors"]/lo["input_application_bits"]))/delta_pp
            slopes.append({"schedule":schedule,"lower_target":lo["target"],"upper_target":hi["target"],
                           "change_in_log10_rejection_per_percentage_point":decades/delta_pp,
                           "change_in_log10_pre_crc_payload_ber_per_percentage_point":raw_slope})
    out={"source":"Independent software AWGN, native XSim, native component synthesis and four separate peripheral routes",
         "clock_mhz":312.5,"target_application_gbps":104.0,"format_ceiling_gbps":31.25*3524*8/8448,
         "average_application_bits_per_word":avg_payload,"clock_budget_per_word":target_clock_budget,
         "required_components_per_half_round_per_tick":per_half,"native_component_synthesis":costs,
         "peripheral_luts_by_separate_route":blocks,"peripheral_lut_sum":peripheral,
         "peripheral_resource_sum_from_separate_routes":independent_resource_sum,"canonical_priority_cases":priorities,
         "projection_excludes_new_control_interconnect_and_packing":True,"schedules":options,"waterfall":waterfall,
         "adjacent_positive_observation_waterfall_slopes":slopes,
         "stop_chase_and_switch_to_qc_ldpc_bch":stopped,"delivered_ber_below_1e_minus_15_proven":False,
         "qc_fallback_frozen_graph_service":{"base_graph_sha256":digest(graph_file),"lift":256,"layers":len(degrees),
            "base_edges":sum(degrees),"degree_histogram":{d:degrees.count(d) for d in sorted(set(degrees))},
            "iterations":6,"checks_per_worst_word":qc_checks,"edge_updates_per_worst_word":qc_edges,
            "required_checks_per_tick":qc_checks/target_clock_budget,"required_edge_updates_per_tick":qc_edges/target_clock_budget,
            "one_256_check_layer_per_tick_ideal_application_gbps":avg_payload*.3125/(6*len(degrees))},
         "full_speed_tpc_ooc_or_bitstream":None,"inputs_sha256":inputs,"script_sha256":digest(ROOT/"tools/wp2_top4_gate.py")}
    p=ROOT/"results/wp2-top4-gate.json";p.write_bytes((json.dumps(out,indent=2)+"\n").encode("utf-8"))
    print("Chase stop-loss",stopped,"LUTs",costs,"schedules",options,flush=True)


if __name__=="__main__":
    main()

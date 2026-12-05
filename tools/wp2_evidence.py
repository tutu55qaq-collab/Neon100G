"""Audit exact FEC service, sample size and the scope of the observed stall-pattern bound."""
import json
import argparse
from math import comb, gcd
from statistics import NormalDist
from common import ROOT, digest

def main():
    directory=ROOT/"results"
    path=directory/"wp2-refined.json"
    data=json.loads(path.read_text())
    points=[]
    for point in data["operating_points"]:
        a,b=point["candidates"]
        assert a["coded_bits"]==b["coded_bits"]==512*4080*8==255*65536
        assert a["hard_errors_before_quantization"]==b["hard_errors_before_quantization"]
        assert gcd(257,58112)==1
        for codec in (a,b):
            assert codec["application_bits"]==512*3524*8
            assert codec["information_padding_bits"]==255*codec["k"]-512*(3524+12)*8
            assert codec["operating_net_gbps"]==31.25*8*3524/8448
            assert not codec["passes_sample_gate"] or (
                codec["invalid_words"]==codec["undetected_wrong_words"]==
                codec["known_application_errors"]==codec["crc_failed_frames"]==0)
        sigma=point["sigma"]
        # A symbol-coordinate wrong decision saturates at -7 iff y <= -6.5 sigma^2.
        pstrong=NormalDist().cdf((-6.5*sigma*sigma-1)/sigma)
        points.append({"realized_pre_fec_ber":a["pre_fec_ber"],"frames_per_candidate":512,
                       "A_delivered":a["delivered_frames"],"B_delivered":b["delivered_frames"],
                       "A_codeword_failures":a["invalid_words"]+a["undetected_wrong_words"],
                       "B_codeword_failures":b["invalid_words"]+b["undetected_wrong_words"],
                       "single_wrong_llr_at_maximum_magnitude_probability":pstrong,
                       "any_4x4_all_wrong_saturated_square_union_bound_per_word":comb(256,4)**2*pstrong**16})
    # Completeness of a radius-two table was independently checked on native RTL.
    locator_path=directory/"wp2-locator-xsim.json"
    locator=json.loads(locator_path.read_text())
    assert locator["mismatches"]==0 and locator["all_syndromes"]==1<<17
    # Four full row+column iterations irrespective of channel, pilot slots or early stop.
    component_count=4*2*256
    capacity=104*4
    data_out={"source":"analytical budgets and finite-sample interpretation of recorded synthetic AWGN and native XSim",
              "operating_points":points,
              "bound_assumptions":"Independent AWGN component signs, fixed quantizer, union over all 4-by-4 position squares. Bounds occurrence of this single saturated pattern class. Other reliabilities, stalls, miscorrections and correlated channels are outside this bound.",
              "observed_directed_patterns":data["targeted_product_patterns"],
              "word_error_one_sided_95pct_upper_zero_of_255_independent_words":1-0.05**(1/255),
              "floor_1e_minus_15_established":False,
              "codeword_bits":65536,"worst_case_component_decodes_per_word":component_count,
              "tested_patterns_per_component":64,"input_coded_bits_per_104_dp_beat":capacity,
              "component_decodes_per_beat_at_104_dp":component_count*capacity/65536,
              "syndrome_locator_queries_per_beat_at_104_dp":component_count*capacity*64/65536,
              "direct_replicated_table_assumptions":"One complete 17-bit-address, 18-bit-result ROM copy per two simultaneously independent Chase syndrome queries.",
              "direct_replicated_table_storage_bits":(1<<17)*18*(832//2),
              "direct_replicated_table_storage_uram288_capacity_equivalents":(1<<17)*18*(832//2)//(4096*72),
              "straight_row_column_store_assumptions":"Read four-bit channel plus four-bit extrinsic, write four-bit extrinsic, for every bit at every component; no local reuse or register forwarding.",
              "straight_row_column_store_bits_per_beat":13*256*(4+4+4),
              "two_ports_of_200_uram_maximum_aggregate_bits_per_beat":200*2*72,
              "source_sha256":{f.name:digest(f) for f in (path,locator_path)}}
    (directory/"wp2-evidence.json").write_bytes((json.dumps(data_out,indent=2)+"\n").encode())
    print(f"{len(points)} paired points, {component_count} component words per worst-case FEC block")

def gate():
    root=ROOT/"results"
    evidence_names=("wp2-refined","wp2-chase-width","wp2-evidence","wp2-locator-xsim","wp2-component-xsim",
                    "wp2-fifo-xsim","wp2-locator-ooc","wp2-fifo-ooc")
    records={n:json.loads((root/(n+".json")).read_bytes()) for n in evidence_names}
    passed=[]
    for point in records["wp2-refined"]["operating_points"]:
        product=point["candidates"][0]
        if product["passes_sample_gate"] and product["frames"]>=100 and product["coded_bits"]>=3000000:
            passed.append(product["pre_fec_ber"])
    units={}
    for label in ("fifo","locator"):
        rec=records["wp2-"+label+"-ooc"]; m=rec["metrics"]; p=rec["register_paths"]
        for file,sha in rec["evidence_sha256"].items():
            if digest(ROOT/"build"/("wp2-"+label+"-ooc")/file)!=sha:
                raise ValueError(f"Native {label} evidence mismatch: {file}")
        units[label]={"lut":m["lut"],"ff":m["ff"],"dsp":m["dsp"],"uram":m["uram"],"bram36":m["bram36_equivalent"],
                      "route_errors":m["route_errors"],"internal_wns_ns":p["setup_slack_ns"],"internal_whs_ns":p["hold_slack_ns"],
                      "ooc_wns_ns":m["wns_ns"],"ooc_whs_ns":m["whs_ns"],"drc_by_rule":m["drc_by_rule"],
                      "expected_memories_and_dsp":rec["expected_memory_and_dsp"]}
    data={"source":"recorded software AWGN, native XSim and routed submodules",
          "selected_for_hardware":"damped Chase-6 eBCH(256,239) square product, four row-column iterations",
          "passed_paired_test_pre_fec_bers":sorted(passed),
          "theoretical_frame_payload_gbps":31.25*3524*8/8448,"rate_measured_on_board":False,
          "sample_gate_pass":bool(passed),"overall_floor_1e_minus_15_established":False,
          "complete_soft_decoder_xsim_worst_case":False,"complete_decoder_routed_ooc":False,
          "routed_submodules":units,
          "naive_replication_832_standalone_locators_lut":832*units["locator"]["lut"],
          "replication_note":"Arithmetic projection of separately routed locators only; control, soft candidate selection, memories, packing and interconnect may change the total.",
          "source_sha256":{n+".json":digest(root/(n+".json")) for n in evidence_names}}
    data["passes_all"]=all((data["sample_gate_pass"],data["overall_floor_1e_minus_15_established"],
                            data["theoretical_frame_payload_gbps"]>=104,data["complete_soft_decoder_xsim_worst_case"],
                            data["complete_decoder_routed_ooc"]))
    (root/"wp2-gate.json").write_bytes((json.dumps(data,indent=2)+"\n").encode())
    print(units,flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--routed",action="store_true",help="Also audit both submodule DCPs and publish the WP2 gate")
    args=parser.parse_args()
    main()
    if args.routed:
        gate()

"""Audit exact FEC service, sample size and the scope of the observed stall-pattern bound."""
import json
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
              "source_sha256":{f.name:digest(f) for f in (path,locator_path)}}
    (directory/"wp2-evidence.json").write_bytes((json.dumps(data_out,indent=2)+"\n").encode())
    print(f"{len(points)} paired points, {component_count} component words per worst-case FEC block")

if __name__=="__main__":
    main()

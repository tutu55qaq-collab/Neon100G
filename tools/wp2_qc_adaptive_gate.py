"""Account for each pass, FIFO burst and hard RAM port under the December 6 limits."""
from collections import deque
from fractions import Fraction
import json
import math
import subprocess
from common import ROOT,digest
from wp2_compare import build


def service(rows, lanes, forced=False):
    # Admit complete words into one ideal pool of interchangeable check lanes.
    # Exact fractional clocks preserve the protocol average and seed-boundary backlog.
    arrival_period=Fraction(512*8448,255*100)
    work_done=Fraction(0); queued=deque();peak=0;peak_wait=Fraction(0);n=0;checks=0
    for row in rows:
        for digit in row[-2]:
            n+=1;arrive=n*arrival_period
            start=max(arrive,work_done)
            while queued and queued[0]<=arrive: queued.popleft()
            if start>arrive: queued.append(start)
            peak=max(peak,len(queued));peak_wait=max(peak_wait,start-arrive)
            demand=(6 if forced else int(digit))*7424
            work_done=start+Fraction(demand,lanes);checks+=demand
    return dict(words=n,lanes=lanes,checks=checks,mean_passes=checks/(n*7424),required_checks_per_protocol_clock=float(checks/(n*arrival_period)),
                waiting_complete_words_peak=peak,waiting_coded_dp_symbols_peak=peak*16384,
                peak_wait_clocks=float(peak_wait),last_word_wait_clocks=float(start-arrive),
                nominal_fifo_dp_symbols=57344)


def main():
    root=ROOT/"results"
    def read(stem): return json.loads((root/(stem+".json")).read_bytes())
    points=read("wp2-qc-adaptive")["points"]
    controls=read("wp2-qc-quantization")
    driver="tools/wp2_qc_floor.cpp";sources,work,env,exe=build([driver],driver=driver)
    directed=json.loads(subprocess.check_output([str(exe)],cwd=work,env=env))
    base=read("wp2-qc-gate")
    options=base["measured_forward_tiles"]+base["wide_fixed_rotations"]
    perim=base["peripherals_from_separate_routes"]
    hard=min(((r["uram"]+r["bram36"])/r["lanes"],r["name"]) for r in options if "fabric" not in r["name"])
    capacity=280-perim["uram"]+560-perim["bram36"]
    results=[]
    for p in points:
        if p["clip"]: continue
        counts=p["totals"]
        bits=counts["delivered_frames"]*3524*8
        trials=[]
        for lanes in (264,272):
            row=service(sorted(p["observations"],key=lambda r:r[0]),lanes)
            row["ideal_compute_limited_delivered_gbps"]=lanes*.3125*bits/row["checks"]
            row["protocol_limited_delivered_gbps"]=31.25*8*3524/8448*counts["delivered_frames"]/counts["frames"]
            row["upper_bound_delivered_gbps"]=min(row["ideal_compute_limited_delivered_gbps"],row["protocol_limited_delivered_gbps"])
            trials.append(row)
        weights={int(w):n for w,n in p["constituent_residual_weights"].items()}
        results.append(dict(target=p["target"],frames=counts["frames"],rejected=counts["rejected_frames"],
                            mean_passes=trials[0]["mean_passes"],traces=trials,
                            damaged_before_crc=counts["corrupt_payload_frames_before_crc"],wrong_bits_before_crc=counts["known_application_errors"],
                            crc_misses=counts["crc_missed_corrupt_payload_frames"],delivered_wrong_bits=counts["delivered_application_errors"],
                            inner_constituents_weight_at_least_three=sum(n for w,n in weights.items() if w>=3),
                            inner_residual_triples=sum(math.comb(w,3)*n for w,n in weights.items() if w>=3)))
    forced=service(points[0]["observations"],264,True)
    points17=[p for p in results if p["rejected"]>0]
    slope=(math.log10(points17[-1]["rejected"]/points17[-1]["frames"])-math.log10(points17[0]["rejected"]/points17[0]["frames"])) / ((points17[-1]["target"]-points17[0]["target"])*100)
    bits=7390363648
    result=dict(source="Native C++ AWGN and directed BCH/CRC controls plus analytical cycle and 72-bit memory-port accounting",
        limits=dict(lut=265000,preferred_lut=245000,dsp=0,uram=280,bram36=560,internal_setup_ns=.100,internal_hold_ns=.020),
        unclipped=results,clipped=[dict(target=p["target"],totals=p["totals"]) for p in points if p["clip"]],
        queue_model="No overhead, one pool, whole-word admissions, exact protocol mean cadence, independent seeds concatenated in numeric order; hardware may also store in-flight words outside front FIFO.",
        forced_six_service=forced,peripherals=perim,available_combined_72bit_macros_for_core=capacity,
        port_bits_each_direction=capacity*72,
        previous_direct_6pass_bits_each_direction=base["direct_posterior_and_compressed_messages_bits_per_direction_per_clock"],
        best_frozen_tile_hard_macros_per_check=hard[0],best_frozen_tile=hard[1],
        relaxed_minimum_macros_under_frozen_tiles={str(l):l*hard[0] for l in (264,272)},directed=directed,
        fixed_point_examples=[{k:r[k] for k in ("target","clip","word","passes")} for r in controls["examples"]],
        log10_frame_reject_slope_per_percentage_point=slope,
        per_low_point_bits=bits,each_low_point_zero_bit_95_upper_if_iid=-math.expm1(math.log(.05)/bits),
        independent_zero_superframe_95_upper=-math.expm1(math.log(.05)/512),
        required_independent_zero_bits_at_95_for_1e_minus15=math.ceil(math.log(.05)/math.log1p(-1.e-15)),
        crc_uniform_conditional_miss_probability=2**-32,unconditional_ber_floor_established=False,
        inputs_sha256={f:digest(work/f) for f in sources},reference_sha256={f:digest(root/f) for f in
            ("wp2-qc-adaptive.json","wp2-qc-quantization.json","wp2-qc-gate.json","wp2-qc-working-points.json","wp2-qc-outer-exhaustive-xsim.json")})
    out=root/"wp2-qc-adaptive-gate.json";out.write_bytes((json.dumps(result,indent=2)+"\n").encode())
    print([(p["target"],p["traces"][-1]["upper_bound_delivered_gbps"]) for p in results],flush=True)


if __name__=="__main__":
    main()

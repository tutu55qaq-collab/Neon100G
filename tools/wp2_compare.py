"""Build and run both four-bit soft codes over identical 512-frame AWGN superframes."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
from statistics import NormalDist
import subprocess
from common import ROOT, digest, stage

def build(extra_sources=(),driver="tools/wp2_fec.cpp",flags=()):
    sources=["tools/wp2_fec.cpp","neon100g/fec/bch.hpp","neon100g/fec/product.hpp","neon100g/fec/qc_ldpc.hpp",
             "neon100g/fec/syndrome_span.hpp",*extra_sources]
    work=stage("wp2-codes",sources)
    compiler=os.environ.get("CXX") or shutil.which("g++") or shutil.which("clang++")
    if compiler is None:
        compiler="C:/Xilinx/Vivado/2019.1/tps/mingw/6.2.0/win64.o/nt/bin/g++.exe"
    env=os.environ.copy()
    env["PATH"]=str(Path(compiler).parent)+os.pathsep+env["PATH"]
    exe=work/("codes.exe" if os.name=="nt" else "codes")
    subprocess.run([compiler,"-O3","-std=c++14",*flags,driver,"-o",str(exe)],cwd=work,env=env,check=True)
    return sources,work,env,exe

def operating_point(work,env,exe,target,seed,refined):
    sigma=1/NormalDist().inv_cdf(1-target)
    options=["refined",str(seed)] if refined else []
    subprocess.run([str(exe),repr(sigma),*options],cwd=work,env=env,check=True)
    a,b=[json.loads((work/(key+".json")).read_text()) for key in ("product","qc_bch")]
    if a["hard_errors_before_quantization"]!=b["hard_errors_before_quantization"] or a["coded_bits"]!=b["coded_bits"]:
        raise ValueError("Candidate A and B channel populations differ")
    for row in (a,b):
        row["pre_fec_ber"]=row["hard_errors_before_quantization"]/row["coded_bits"]
        row["operating_net_gbps"]=31.25*8*row["payload_bytes_per_frame"]/8448
        row["native_maximum_net_gbps"]=31.25*8*row["maximum_integer_payload_bytes_per_frame"]/8448
        row["passes_sample_gate"]=(row["pre_fec_ber"]>=0.016 and row["delivered_frames"]==row["frames"]
                                  and row["known_application_errors"]==0 and row["undetected_wrong_words"]==0)
    return {"target_pre_quantization_ber":target,"noise_seed":seed,"sigma":sigma,"candidates":[a,b]}

def main(refined):
    sources,work,env,exe=build()
    cases=[(0.0168,0x2bc141)]
    if refined:
        cases += [(0.0163,0x594d13),(0.0172,0x2a82c5),(0.0185,0x8d8105)]
    points=[operating_point(work,env,exe,target,seed,refined) for target,seed in cases]
    first=points[0]
    a,b=first["candidates"]
    dest=ROOT/"results"
    graph=dest/"wp2-qc-base.txt"
    # Publish the lift used in the actual measurement, independent of compiler/library shuffles.
    graph.write_bytes((work/"qc-base.txt").read_text().replace(" \n","\n").encode("ascii"))
    out={"source":"software AWGN, synthetic signed Gray-QPSK components; component excess, CRC and sequence checked",
         "design":"512 x 8448 DP symbols, 288 training/pilot symbols per frame, 255 x 65536 coded bits",
         **first,
         "llr":"round-to-even(y/sigma^2), signed symmetric [-7,7]; decoder only sees LLR",
         "product":"eBCH(256,239)^2, exhaustive radius-two component repair, six least reliable bits, four row/column iterations",
         "control":"lift 256, 29x256 dual-diagonal QC parity matrix, 3/5-degree information columns, no length-four cycles; four-bit check messages, normalized 3/4 layered min-sum, six iterations, shortened BCH(1023,1003) outer",
         "component_one_or_two_flips_verified":256+256*255//2,"targeted_product_patterns":json.loads((work/"stress.json").read_text()),
         "word_error_95pct_upper_if_zero_independent_words":1-math.pow(0.05,1/a["words"]),
         "floor_1e_minus_15":"unverified; the code distance and this finite sample do not establish the iterative decoder error floor",
         "qc_graph_sha256":digest(graph),"inputs_sha256":{p:digest(ROOT/p) for p in sources+["tools/wp2_compare.py"]}}
    if refined:
        out.update(product_feedback="missing-rival vote 1,2,3,4; halve finite rival extrinsic before saturation",
                   outer_interleaver="inner_position=(257*outer_position) mod 58112",operating_points=points)
    name="wp2-refined.json" if refined else "wp2-codes.json"
    (dest/name).write_bytes((json.dumps(out,indent=2)+"\n").encode("utf8"))
    for point in points:
        for row in point["candidates"]:
            print(row["name"],row["pre_fec_ber"],row["delivered_frames"],row["known_application_errors"],flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refined",action="store_true")
    main(parser.parse_args().refined)

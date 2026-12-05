"""Build and run both four-bit soft codes over identical 512-frame AWGN superframes."""
import json
import math
import os
from pathlib import Path
import shutil
from statistics import NormalDist
import subprocess
from common import ROOT, digest, stage

def main():
    sources=["tools/wp2_fec.cpp","neon100g/fec/bch.hpp","neon100g/fec/product.hpp","neon100g/fec/qc_ldpc.hpp"]
    work=stage("wp2-codes",sources)
    compiler=os.environ.get("CXX") or shutil.which("g++") or shutil.which("clang++")
    if compiler is None:
        compiler="C:/Xilinx/Vivado/2019.1/tps/mingw/6.2.0/win64.o/nt/bin/g++.exe"
    env=os.environ.copy()
    env["PATH"]=str(Path(compiler).parent)+os.pathsep+env["PATH"]
    exe=work/("codes.exe" if os.name=="nt" else "codes")
    subprocess.run([compiler,"-O3","-std=c++14",sources[0],"-o",str(exe)],cwd=work,env=env,check=True)
    target=0.0168
    sigma=1/NormalDist().inv_cdf(1-target)
    subprocess.run([str(exe),repr(sigma)],cwd=work,env=env,check=True)
    a,b=[json.loads((work/(key+".json")).read_text()) for key in ("product","qc_bch")]
    if a["hard_errors_before_quantization"]!=b["hard_errors_before_quantization"] or a["coded_bits"]!=b["coded_bits"]:
        raise ValueError("Candidate A and B channel populations differ")
    for row in (a,b):
        row["pre_fec_ber"]=row["hard_errors_before_quantization"]/row["coded_bits"]
        row["operating_net_gbps"]=31.25*8*row["payload_bytes_per_frame"]/8448
        row["native_maximum_net_gbps"]=31.25*8*row["maximum_integer_payload_bytes_per_frame"]/8448
        row["passes_sample_gate"]=(row["pre_fec_ber"]>=0.016 and row["delivered_frames"]==row["frames"]
                                  and row["known_application_errors"]==0 and row["undetected_wrong_words"]==0)
    dest=ROOT/"results"
    graph=dest/"wp2-qc-base.txt"
    # Publish the lift used in the actual measurement, independent of compiler/library shuffles.
    graph.write_bytes((work/"qc-base.txt").read_text().replace(" \n","\n").encode("ascii"))
    out={"source":"software AWGN, synthetic signed Gray-QPSK components; component excess, CRC and sequence checked",
         "design":"512 x 8448 DP symbols, 288 training/pilot symbols per frame, 255 x 65536 coded bits",
         "target_pre_quantization_ber":target,"sigma":sigma,"noise_seed":0x2bc141,
         "llr":"round-to-even(y/sigma^2), signed symmetric [-7,7]; decoder only sees LLR",
         "product":"eBCH(256,239)^2, exhaustive radius-two component repair, six least reliable bits, four row/column iterations",
         "control":"lift 256, 29x256 dual-diagonal QC parity matrix, 3/5-degree information columns, no length-four cycles; four-bit check messages, normalized 3/4 layered min-sum, six iterations, shortened BCH(1023,1003) outer",
         "component_one_or_two_flips_verified":256+256*255//2,"candidates":[a,b],"targeted_product_patterns":json.loads((work/"stress.json").read_text()),
         "word_error_95pct_upper_if_zero_independent_words":1-math.pow(0.05,1/a["words"]),
         "floor_1e_minus_15":"unverified; the code distance and this finite sample do not establish the iterative decoder error floor",
         "qc_graph_sha256":digest(graph),"inputs_sha256":{p:digest(ROOT/p) for p in sources+["tools/wp2_compare.py"]}}
    (dest/"wp2-codes.json").write_bytes((json.dumps(out,indent=2)+"\n").encode("utf8"))
    for row in (a,b): print(row["name"],row["pre_fec_ber"],row["delivered_frames"],row["known_application_errors"],flush=True)

if __name__=="__main__":
    main()

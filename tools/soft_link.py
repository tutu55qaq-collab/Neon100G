"""Pass captured hardware-simulation LLRs into the independent software TPC decoder."""
import argparse
import hashlib
import json
from pathlib import Path
from random import Random
import shutil
from statistics import NormalDist
import sys
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage
sys.path.insert(0,str(ROOT))
from neon100g import tpc
from sim.vectors import packed

def quantize(sample,gain):
    product=sample*gain
    magnitude=(abs(product)+2048)//4096
    return tpc.bounded_llr(-magnitude if product<0 else magnitude)

def vector(samples,gains):
    ordered=[samples[4*k+c] for c in range(4) for k in range(8)]
    expected=[quantize(x,gains[(i%4)//2]) for i,x in enumerate(samples)]
    return f"1 {gains[0]:04x} {gains[1]:04x} {packed(ordered,16)} {packed(expected,4)}\n"

def main(bin_dir):
    files=["rtl/llr_demap.sv","sim/tb_llr.sv"]
    work=stage("soft-link",files)
    idle="0 0000 0000 0 0\n"
    rng=Random(0x51A7)
    frames=[tpc.frame_record(0x100000000+i,rng.randbytes(tpc.PAYLOAD)) for i in range(tpc.FRAMES)]
    encoded=tpc.encode_group(frames)
    truth=tpc.bit_stream(encoded)
    sigma=1/NormalDist().inv_cdf(1-0.013)
    amplitude=(800,1100)
    gains=tuple(round(4096/(a*sigma*sigma)) for a in amplitude)
    edges=(-32768,-32767,-15,-14,-13,-3,-2,-1,0,1,2,3,13,14,15,32767)
    prefix=0
    with (work/"llr-vectors.txt").open("w",encoding="ascii",newline="\n") as stream:
        for pair in ((0,65535),(2048,4096),(4096,2048),(37,18)):
            stream.write(vector(list(edges)*2,pair))
            prefix+=1
        for i in range(0,len(truth),32):
            values=[round(amplitude[(j%4)//2]*((1-2*b)+rng.gauss(0,sigma)))
                    for j,b in enumerate(truth[i:i+32])]
            stream.write(vector(values,gains))
            if (i//32)%19==4:
                stream.write(idle)
        stream.write(idle*5)
    run_tool(bin_dir,"xvlog",["--sv",*files],work,"compile.txt")
    run_tool(bin_dir,"xelab",["--mt","2","--timescale","1ns/1ps","tb_llr","-s","neon_llr"],
             work,"elaborate.txt")
    run_tool(bin_dir,"xsim",["neon_llr","-R"],work,"simulation.txt")
    capture=(work/"llr-capture.txt").read_text(encoding="ascii").splitlines()
    expected_beats=prefix+len(truth)//32
    if len(capture)!=expected_beats or f"NEON_LLR_PASS beats={expected_beats}" not in (work/"simulation.txt").read_text(errors="replace"):
        raise ValueError("Native LLR capture incomplete")
    actual=[]
    for line in capture[prefix:]:
        bits=int(line,16)
        for j in range(32):
            nibble=(bits>>(4*j))&15
            actual.append(nibble-16 if nibble>=8 else nibble)
    blocks=[tpc.decode_block(actual[i:i+tpc.N]) for i in range(0,len(actual),tpc.N)]
    out=tpc.split_records(blocks)
    if len(blocks)!=tpc.CODEWORDS or len(out)!=len(frames) or any(len(a)!=len(b) for a,b in zip(out,frames)):
        raise ValueError("Decoded codeword, frame, or payload length mismatch")
    app_errors=sum((u^v).bit_count() for a,b in zip(out,frames) for u,v in zip(a[8:-4],b[8:-4]))
    record={"source":"Vivado 2019.1 XSim LLR demapper followed by a software product-code decoder",
            "input":"equalized Gray QPSK I/Q counts, synthetic AWGN; no ADC, timing or carrier loop",
            "input_seed":0x51A7,"target_uncoded_ber":0.013,"gain_q12":list(gains),
            "native_valid_beats":len(capture),"directed_edge_beats":prefix,"native_soft_bits":len(actual),
            "bit_exact_llr_mismatches":0,"hard_errors_from_llr_sign":sum((v<0)!=bool(b) for v,b in zip(actual,truth)),
            "failed_product_words":sum(not w.code_checks_pass for w in blocks),
            "crc_failed_frames":sum(not tpc.frame_valid(f) for f in out),
            "sequence_mismatch_frames":sum(a[:8]!=b[:8] for a,b in zip(out,frames)),
            "compared_application_bits":len(frames)*tpc.PAYLOAD*8,"application_errors":app_errors,
            "capture_sha256":hashlib.sha256(("".join(s+"\n" for s in capture)).encode("ascii")).hexdigest(),
            "inputs_sha256":{f:digest(ROOT/f) for f in files+["neon100g/tpc.py","tools/soft_link.py","sim/vectors.py"]}}
    for key in ("failed_product_words","crc_failed_frames","sequence_mismatch_frames","application_errors"):
        if record[key]:
            raise ValueError(f"Seeded LLR link regression failed: {key}={record[key]}")
    if not record["hard_errors_from_llr_sign"]:
        raise ValueError("Seeded waveform did not exercise error correction")
    evidence = ROOT/"build/soft-link"
    evidence.mkdir(parents=True,exist_ok=True)
    for name in ("compile.txt","elaborate.txt","simulation.txt","llr-vectors.txt","llr-capture.txt"):
        shutil.copyfile(work/name,evidence/name)
    dest=ROOT/"results/llr-xsim-tpc.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_bytes((json.dumps(record,indent=2)+"\n").encode("utf8"))
    for key in ("native_soft_bits","hard_errors_from_llr_sign","failed_product_words","crc_failed_frames","application_errors"):
        print(key,record[key])
    print("Native capture and vectors",work)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin",type=Path,default=DEFAULT_BIN)
    main(parser.parse_args().bin)

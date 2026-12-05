"""Decode neighboring AWGN words in native RTL so complete cross-word CRC records can be recovered."""
import argparse
import json
import re
import subprocess
from statistics import NormalDist
from common import DEFAULT_BIN,ROOT,digest,run_tool,stage
from wp2_compare import build
from wp2_pair import FILES
from wp2_hardware import publish

K=239*239
RECORD=3536


def main(four_rounds=False):
    files=[*FILES,"rtl/bch256_math.svh","rtl/chase_component.sv","rtl/rectangle_check.sv",
           "rtl/syndrome_span.sv","rtl/syndrome_span_pipe.sv","rtl/product_decoder.sv",
           "rtl/llr_rate_fifo.sv","rtl/product_rx.sv","sim/tb_wp2_window.sv","tools/wp2_window.py"]
    name="wp2-four-round-stream-xsim" if four_rounds else "wp2-window-xsim"
    work=stage(name,files)
    sources,model,env,exe=build()
    sigma=1/NormalDist().inv_cdf(1-.017)
    groups=[]
    if four_rounds:
        subprocess.run([str(exe),"--four-round-window"],cwd=model,env=env,check=True)
        groups=[(0,0,6,model)]
    else:
        samples=json.loads((ROOT/"results/wp2-stall-holdout.json").read_bytes())["words"]
        for sample in samples:
            seed=sample["seed"];center=int(sample["word"].removeprefix("product-w"))
            path=model/str(seed);path.mkdir()
            subprocess.run([str(exe),str(sigma),"release",str(seed),"span"],cwd=path,check=True,stderr=subprocess.DEVNULL,
                           env=dict(env,NEON_CAPTURE_WORD_CENTER=str(center),NEON_CAPTURE_RECEIVED_RECORDS="1"))
            groups.append((seed,center-1,3,path))
    with (work/"window-input.txt").open("w",encoding="ascii",newline="\n") as f:
        for seed,first_word,nwords,path in groups:
            for w in range(first_word,first_word+nwords):
                llr=(path/f"window-{w}.llr").read_bytes();bits=(path/f"window-{w}.info").read_bytes()
                if len(llr)!=65536 or len(bits)!=K: raise ValueError("Incomplete window")
                f.write((path/f"window-{w}.status").read_text().strip()+"\n")
                for r in range(256):
                    soft="".join(format(v&15,"x") for v in reversed(llr[r*256:r*256+256]))
                    systematic=bits[(r-16)*239:(r-15)*239] if 16<=r<255 else ()
                    expected=sum(v<<(j+16) for j,v in enumerate(systematic))
                    f.write(f"{soft} {expected:064x}\n")
    if sum(g[2] for g in groups)!=6: raise ValueError("Expected six consecutive received words across the windows")
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*[s for s in files if s.endswith(".sv")]],work,"compile.txt")
    bench="tb_wp2_four_round_stream" if four_rounds else "tb_wp2_window"
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps",bench,"-s","window"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["window","-R"],work,"sim.txt")
    log=(work/"sim.txt").read_text(errors="replace")
    hit=re.search(r"^NEON_WINDOW_PASS (.+)$",log,re.M)
    if not hit: raise ValueError(log[-1600:])
    counts={k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",hit[1])}
    if counts["words"]!=6 or counts["checked_info_bits"]!=6*K: raise ValueError(counts)
    lines=(work/"window-capture.txt").read_text().splitlines()
    if len(lines)!=6*256: raise ValueError("Incomplete native capture")
    logs=["window-input.txt","window-capture.txt","compile.txt","elab.txt","sim.txt"]
    windows=[];consumed=0
    for seed,first_word,nwords,path in groups:
        raw=[];valid=[]
        for w in range(nwords):
            flags=set()
            for r in range(256):
                index=(consumed+w)*256+r
                order,ok,row=lines[index].split()
                if int(order)!=index: raise ValueError("Reordered capture")
                flags.add(int(ok))
                if 16<=r<255:
                    value=(int(row,16)>>16)&((1<<239)-1)
                    raw.append(f"{value:0239b}"[::-1])
            if len(flags)!=1: raise ValueError("Inconsistent word status")
            valid.append(flags.pop())
        consumed+=nwords
        info="".join(raw);start=first_word*K;size=8*RECORD
        first=(start+size-1)//size;end=min(512,(start+len(info))//size)
        received=bytearray();fec=bytearray()
        for frame in range(first,end):
            offset=frame*size-start
            received+=int(info[offset:offset+size],2).to_bytes(RECORD,"big")
            fec.append(all(valid[offset//K:(offset+size-1)//K+1]))
        region=slice(first*RECORD,end*RECORD)
        expected=(path/("tx-records.bin" if four_rounds else "rx-records.bin")).read_bytes()[region]
        expected_fec=bytes([1])*(end-first) if four_rounds else (path/"frame-fec.bin").read_bytes()[first:end]
        if received!=expected or fec!=expected_fec:
            raise ValueError("Cross-word native frames disagree with the independent receiver")
        for ending,b in (("rx",received),("fec",fec),("reference",(path/"tx-records.bin").read_bytes()[region])):
            filename=f"{seed}-{ending}.bin";(work/filename).write_bytes(b);logs.append(filename)
        windows.append({"seed":seed,"first_word":first_word,"last_word":first_word+nwords-1,"first_frame":first,
                        "frames":end-first,"fec_accepted_frames":sum(fec)})
    source="six consecutive correctable four-round words without output stalls" if four_rounds else "independent AWGN windows"
    out={"source":"Vivado 2019.1 XSim, LLR through front FIFO, product and rank-eight recovery: "+source,
         "counters":counts,"windows":windows,"generator_inputs_sha256":{s:digest(model/s) for s in sources}}
    publish(name,work,files,logs,out)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--four-rounds",action="store_true",help="Deliver six consecutive valid full-iteration words under continuous input")
    main(p.parse_args().four_rounds)

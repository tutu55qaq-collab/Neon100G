"""Check actual committed application-port transfers after eBCH word packing and CRC."""
import argparse
from functools import lru_cache
import json
import re
import zlib
from common import DEFAULT_BIN,ROOT,digest,run_tool,stage
from ooc import read_metrics
from wp2_hardware import TCL,XDC,publish
from wp2_pair import FILES

K=239*239
SIZE=3536
BASE=0x100000000
RECEIVER_RTL=[*FILES,"rtl/bch256_math.svh","rtl/chase_component.sv","rtl/rectangle_check.sv",
              "rtl/syndrome_span.sv","rtl/syndrome_span_pipe.sv","rtl/product_decoder.sv","rtl/llr_rate_fifo.sv",
              "rtl/product_rx.sv","rtl/fec_receiver.sv"]
PAYLOAD_RTL=["rtl/fec_crc_masks.svh","rtl/fec_frame_check.sv","rtl/fec_payload.sv"]


def capture(name):
    result=json.loads((ROOT/"results"/(name+".json")).read_bytes())
    directory=ROOT/"build"/name
    soft=[line.split()[0] for line in (directory/"window-input.txt").read_text().splitlines() if len(line)>100]
    hard=[line.split()[1:] for line in (directory/"window-capture.txt").read_text().splitlines()]
    cursor=0;cases=[]
    for item in result["windows"]:
        first=item["first_word"];nrows=256*(item["last_word"]+1-first);seed=item["seed"]
        rows=[(int(ok),s,bits) for s,(ok,bits) in zip(soft[cursor:cursor+nrows],hard[cursor:cursor+nrows])]
        cursor+=nrows
        rx=(directory/f"{seed}-rx.bin").read_bytes();tx=(directory/f"{seed}-reference.bin").read_bytes()
        flags=(directory/f"{seed}-fec.bin").read_bytes()
        frames=[]
        for j,ok in enumerate(flags):
            received=rx[SIZE*j:SIZE*(j+1)];want=tx[SIZE*j:SIZE*(j+1)]
            crc=zlib.crc32(received[:-4])==int.from_bytes(received[-4:],"big")
            seq=int.from_bytes(received[:8],"big")==BASE+item["first_frame"]+j
            frames.append((int(crc)*4+int(seq)*2+ok,want))
        cases.append((first,item["first_frame"]*8*SIZE-first*K,BASE+item["first_frame"],rows,frames))
    if cursor!=len(soft) or cursor!=len(hard): raise ValueError("Window bounds")
    return cases


def wrap_case():
    @lru_cache(maxsize=None)
    def record(i):
        body=(BASE+i).to_bytes(8,"big")+bytes((17*i+29*j+(j>>5))&255 for j in range(3524))
        return body+zlib.crc32(body).to_bytes(4,"big")
    record_bits=SIZE*8;first_word=252;rows=[]
    for absolute_word in range(first_word,first_word+6):
        epoch,w=divmod(absolute_word,255)
        for r in range(256):
            row=0
            if 16<=r<255:
                for j in range(239):
                    i=w*K+239*(r-16)+j;f,b=divmod(i,record_bits)
                    # Nonzero padding and a failed padding-only word exercise the superframe transition.
                    v=(record(epoch*512+f)[b//8]>>(7-b%8))&1 if f<512 else (j^r)&1
                    row|=v<<(16+j)
            rows.append((int(w!=254),"0",f"{row:064x}"))
    first=(first_word*K+record_bits-1)//record_bits;end=512+(3*K)//record_bits
    return first_word,first*record_bits-first_word*K,BASE+first,rows,[(7,record(i)) for i in range(first,end)]


def isolated_fec_rejection(case):
    word,skip,seq,original,frames=case
    rows=[(0 if i//256==1 else ok,s,h) for i,(ok,s,h) in enumerate(original)]
    tested=[]
    for j,(v,frame) in enumerate(frames):
        offset=skip+j*SIZE*8
        touches_middle=offset//K<=1<=(offset+SIZE*8-1)//K
        if v!=7: raise ValueError("Isolated FEC control requires clean records")
        tested.append((6 if touches_middle else 7,frame))
    if not any(v==6 for v,_ in tested) or not any(v==7 for v,_ in tested): raise ValueError("FEC control geometry")
    return word,skip,seq,rows,tested


def simulate_cases(work,files,cases,bench):
    with (work/"payload-input.txt").open("w",encoding="ascii",newline="\n") as f:
        for i,(word,skip,seq,rows,frames) in enumerate(cases):
            if not 0<=skip<8*SIZE: raise ValueError("Frame phase")
            f.write(f"{i} {word} {skip} {seq:x} {len(rows)} {len(frames)}\n")
            for ok,s,h in rows: f.write(f"{ok} {s} {h}\n")
            for verdict,frame in frames:
                f.write(f"{verdict:03b}\n")
                for off in range(0,SIZE,64): f.write(f"{int.from_bytes(frame[off:off+64],'little'):0128x}\n")
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*[s for s in files if s.endswith(".sv")]],work,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps",bench,"-s","payload"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["payload","-R"],work,"sim.txt")
    log=(work/"sim.txt").read_text(errors="replace")
    rows=[{k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",s)} for s in re.findall(r"^NEON_PAYLOAD_CASE (.+)$",log,re.M)]
    if "NEON_PAYLOAD_PASS" not in log or len(rows)!=len(cases): raise ValueError(log[-1700:])
    for r,case in zip(rows,cases):
        accepted=sum(v==7 for v,_ in case[-1])
        if (r["delivered"],r["bytes"],r["rejected"])!=(accepted,3524*accepted,len(case[-1])-accepted): raise ValueError(r)
    return rows


def route_payload(name,top,work,files,options=()):
    run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",TCL,"-tclargs",top,*options],work,"native.txt")
    paths=dict(line.split(" ",1) for line in (work/"internal-paths.txt").read_text().splitlines())
    out={"source":"Vivado 2019.1 SLR3 placement and routing","top":top,"metrics":read_metrics(work),"register_paths":paths}
    logs=["native.txt","route.rpt","timing.rpt","utilization.rpt","drc.rpt","internal-paths.txt","unit.dcp"]
    if top in ("neon_fec_paired_payload","neon_fec_paired_receiver","neon_qc_payload_receiver","neon_qc_burst_receiver","neon_qc_parallel_payload","neon_qc_link_fixed"):
        logs.extend(["hierarchy.rpt","internal-setup.rpt","internal-hold.rpt"])
        trace=(work/"internal-setup.rpt").read_text(errors="replace")
        delay=re.search(r"Data Path Delay:\s+([\d.]+)ns\s+\(logic ([\d.]+)ns\s+\([\d.]+%\)\s+route ([\d.]+)ns\s+\(([\d.]+)%\)",trace)
        levels=re.search(r"Logic Levels:\s+(\d+)",trace)
        if not delay or not levels: raise ValueError("Missing internal setup path breakdown")
        out["critical_internal_setup"]={key:float(value) for key,value in zip(
            ("data_ns","logic_ns","routing_ns","routing_percent"),delay.groups())}
        out["critical_internal_setup"]["logic_levels"]=int(levels[1])
    publish(name,work,files,logs,out)


def main(full,physical):
    name="wp2-"+("receiver" if full else "payload")+("-ooc" if physical else "-xsim")
    files=(RECEIVER_RTL if full else [])+PAYLOAD_RTL+([TCL,XDC] if physical else ["sim/tb_fec_payload.sv","tools/wp2_payload.py"])
    work=stage(name,files)
    if physical:
        route_payload(name,"neon_fec_receiver" if full else "neon_fec_payload",work,files)
        return
    inputs=("wp2-window-xsim","wp2-four-round-stream-xsim")
    cases=[*capture(inputs[0]),*capture(inputs[1])]
    if not full: cases.extend((wrap_case(),isolated_fec_rejection(cases[0])))
    rows=simulate_cases(work,files,cases,"tb_fec_receiver" if full else "tb_fec_payload")
    if not full and not any(r["in_stalls"] and r["out_stalls"] for r in rows): raise ValueError("Missing output bank backpressure")
    out={"source":"Vivado 2019.1 native XSim, enabled bytes actually accepted on a 512-bit application port",
         "input_boundary":"original signed LLR chunks" if full else "decoded word rows",
         "cases":["independent seed 19976568","independent seed 19992348","six valid four-round words"]+
                 ([] if full else ["superframe wrap","CRC-correct records crossing a forced invalid word"]),
         "counters":rows,"accepted_payload_bit_mismatches":0,
         "source_capture_sha256":{s:digest(ROOT/"results"/(s+".json")) for s in inputs}}
    if full: out["four_round_application_gbps_at_nominal_312_5_mhz"]=rows[2]["bytes"]*8*.3125/rows[2]["ticks"]
    publish(name,work,files,["payload-input.txt","compile.txt","elab.txt","sim.txt"],out)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("xsim","ooc"));p.add_argument("--full",action="store_true",help="Include the LLR FIFO and complete decoder")
    a=p.parse_args();main(a.full,a.mode=="ooc")

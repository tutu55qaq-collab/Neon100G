"""Independently form row and column syndromes for captured natural AWGN failures and directed controls."""
import argparse
import json
import re
from common import DEFAULT_BIN,ROOT,run_tool,stage
from wp2_hardware import publish,TCL,XDC
from wp2_locator import field,multiply
from wp2_pair import FILES
from ooc import read_metrics


def main(pipelined=False):
    rtl="rtl/syndrome_span.sv";tb="sim/tb_syndrome_span.sv"
    files=[rtl,"rtl/syndrome_span_pipe.sv","rtl/bch256_math.svh",tb]
    name="wp2-span-local-xsim" if pipelined==2 else "wp2-span-pipe-xsim" if pipelined else "wp2-span-xsim"
    work=stage(name,files)
    tags=[65536|(multiply(multiply(x,x),x)<<8)|x for x in field()]+[65536]
    replay=json.loads((ROOT/"results/wp2-stall-replay.json").read_bytes())
    cases=[]
    for rec in replay["words"]:
        stem=ROOT/"build/wp2-stall-replay"/(str(rec["seed"])+"-"+rec["word"])
        raw=stem.with_suffix(".hard").read_bytes()
        for axis,label in ((False,"row"),(True,"col")):
            expected=rec["halves"][-1]["span_"+("cols" if axis else "rows")+"_valid"]
            candidate=stem.with_suffix("."+label).read_bytes() if expected else raw
            cases.append((raw,candidate,axis,expected))
    zero=bytes(65536)
    cases.append((zero,zero,False,0))
    # Five independent bad coordinates, including the extension bit.
    sparse=bytearray(zero)
    for r,c in enumerate((0,16,48,127,255)): sparse[256*r+c]=1
    cases.append((sparse,zero,False,1))
    # Zero row syndromes with a wrong (valid) row word cannot certify a repair.
    bad=bytearray(zero)
    for c in (16,17,18,19,32,114): bad[c]=1
    cases.append((bad,bad,False,0))
    # The row subspace suggests a correction, but the orthogonal check includes a valid-row perturbation.
    mixed=bytearray(sparse)
    for c in (16,17,18,19,32,114): mixed[256*20+c]^=1
    cases.append((mixed,mixed,False,0))
    if pipelined==2:
        # Keep all row data solvable and introduce an inconsistency only in the final compare cycle.
        cases.append((sparse,sparse,False,0))
    with (work/"span.txt").open("w",encoding="ascii",newline="\n") as f:
        for index,(raw,correct,transpose,ok) in enumerate(cases):
            rows=[0]*256;cols=[0]*256;patch=[0]*256
            for p,v in enumerate(raw):
                r,c=divmod(p,256)
                if transpose: r,c=c,r
                if v: rows[r]^=tags[c];cols[c]^=tags[r]
                if v!=correct[p]: patch[r]|=1<<c
            if pipelined==2 and index==len(cases)-1: cols[255]^=1
            f.write(str(ok)+"\n")
            for r in range(256): f.write(f"{rows[r]:05x} {cols[r]:05x} {patch[r]:064x}\n")
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*[f for f in files if f.endswith(".sv")]],work,"compile.txt")
    bench="tb_syndrome_span_local" if pipelined==2 else "tb_syndrome_span_pipe" if pipelined else "tb_syndrome_span"
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps",bench,"-s","span"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["span","-R"],work,"sim.txt")
    log=(work/"sim.txt").read_text(errors="replace")
    hit=re.search(r"NEON_SPAN_PASS words=(\d+) accepted=(\d+) rejected=(\d+)",log)
    if not hit or int(hit[1])!=len(cases) or int(hit[2])!=sum(row[3] for row in cases):
        raise ValueError(log[-1600:])
    data={"source":"Vivado 2019.1 standalone XSim; natural AWGN captures and directed syndrome controls",
          "word_axes":len(cases),"accepted":int(hit[2]),"rejected":int(hit[3]),"patch_bit_mismatches":0}
    publish(name,work,files,["compile.txt","elab.txt","sim.txt","span.txt"],data)


def word_test(pipelined=False,holdout=False):
    files=[*FILES,"rtl/bch256_math.svh","rtl/chase_component.sv","rtl/rectangle_check.sv",
           "rtl/syndrome_span.sv","rtl/syndrome_span_pipe.sv","rtl/product_decoder.sv","sim/tb_span_product.sv"]
    variant="-local" if pipelined==2 else "-pipe" if pipelined else ""
    name=f"wp2-span{variant}-{'holdout' if holdout else 'word'}-xsim"
    work=stage(name,files)
    capture="wp2-stall-holdout" if holdout else "wp2-stall-replay"
    records=json.loads((ROOT/"results"/(capture+".json")).read_bytes())["words"]
    tx_errors=0;rejected_errors=0
    with (work/"natural-words.txt").open("w",encoding="ascii",newline="\n") as stream:
        for k,rec in enumerate(records):
            stem=ROOT/"build"/capture/(str(rec["seed"])+"-"+rec["word"])
            raw=stem.with_suffix(".llr").read_bytes()
            accepted=rec["halves"][-1]["span_rows_valid"]
            golden=stem.with_suffix(".row" if accepted else ".hard").read_bytes()
            tx=stem.with_suffix(".tx").read_bytes()
            errors=sum(x!=y for x,y in zip(golden,tx))
            if accepted: tx_errors+=errors
            else: rejected_errors+=errors
            stream.write(f"{k} {accepted}\n")
            for start in range(0,65536,256):
                soft="".join(format(v&15,"x") for v in reversed(raw[start:start+256]))
                hard=sum(v<<j for j,v in enumerate(golden[start:start+256]))
                stream.write(f"{soft} {hard:064x}\n")
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*[f for f in files if f.endswith(".sv")]],work,"compile.txt")
    bench="tb_span_product_local" if pipelined==2 else "tb_span_product_pipe" if pipelined else "tb_span_product"
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps",bench,"-s","product"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["product","-R"],work,"sim.txt")
    log=(work/"sim.txt").read_text(errors="replace");hit=re.search(r"^NEON_SPAN_WORD_PASS (.+)$",log,re.M)
    if not hit: raise ValueError(log[-1600:])
    data={k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",hit[1])}
    if data["words"]!=len(records) or data["checked_bits"]!=65536*len(records): raise ValueError(data)
    data.update(source="Vivado 2019.1 full 64-candidate four-round product XSim from natural LLR captures",
                terminal_errors_in_accepted_coded_words=tx_errors,terminal_errors_in_rejected_coded_words=rejected_errors,
                capture_set=capture)
    publish(name,work,files,["compile.txt","elab.txt","sim.txt","natural-words.txt"],data)


def route(pipelined=False):
    module="syndrome_span_pipe" if pipelined else "syndrome_span"
    files=["rtl/"+module+".sv","rtl/bch256_math.svh",TCL,XDC]
    name="wp2-span-local-ooc" if pipelined==2 else "wp2-span-pipe-ooc" if pipelined else "wp2-span-ooc";work=stage(name,files)
    generic=[str(int(pipelined==2))] if pipelined else []
    run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",TCL,"-tclargs","neon_"+module,*generic],work,"native.txt")
    data={"source":"Vivado 2019.1 SLR3 post-pass OOC","metrics":read_metrics(work),
          "register_paths":dict(x.split(" ",1) for x in (work/"internal-paths.txt").read_text().splitlines())}
    publish(name,work,files,["native.txt","timing.rpt","utilization.rpt","route.rpt","drc.rpt","internal-paths.txt","unit.dcp"],data)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",nargs="?",choices=("xsim","word","ooc"),default="xsim")
    impl=p.add_mutually_exclusive_group()
    impl.add_argument("--pipelined",action="store_true")
    impl.add_argument("--local-verify",action="store_true",help="Pipeline coordinate matching and the orthogonal column comparison")
    p.add_argument("--holdout",action="store_true",help="Use the independent AWGN words for the full decoder XSim")
    a=p.parse_args()
    impl=2 if a.local_verify else int(a.pipelined)
    if a.mode=="word": word_test(impl,a.holdout)
    elif a.holdout: p.error("--holdout requires word")
    else: {"xsim":main,"ooc":route}[a.mode](impl)

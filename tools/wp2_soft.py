"""Native XSim and physical implementation for the soft decoder datapath."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import zlib
from common import DEFAULT_BIN, ROOT, run_tool, stage
from ooc import read_metrics
from wp2_hardware import publish, TCL, XDC
from wp2_pair import FILES


def check_frames(work):
    reference=(work/"reference-frames.bin").read_bytes()
    actual=(work/"word-capture.txt").read_text().splitlines()
    size=3536
    if len(reference)!=10*size or len(actual)!=5*256:
        raise ValueError("Incomplete frame reference or RTL capture")
    result={"frames":10,"valid_delivered":0,"rejected":0,"crc_failures":0,"sequence_failures":0,
            "known_payload_errors":0,"delivered_payload_errors":0}
    for w in range(5):
        bits=bytearray()
        valid=None
        for r in range(256):
            wi,ri,accepted,hexword=actual[w*256+r].split()
            if (int(wi),int(ri))!=(w,r) or (valid is not None and int(accepted)!=valid):
                raise ValueError("Disordered captured rows")
            valid=int(accepted)
            if 16<=r<255:
                value=int(hexword,16)
                bits.extend((value>>c)&1 for c in range(16,255))
        for frame in range(2):
            base=frame*size*8
            rx=bytes(sum(bits[base+8*i+k]<<(7-k) for k in range(8)) for i in range(size))
            i=2*w+frame
            tx=reference[i*size:(i+1)*size]
            seq=int.from_bytes(rx[:8],"big")==0x100000000+i
            crc=zlib.crc32(rx[:-4])==int.from_bytes(rx[-4:],"big")
            errors=sum((a^b).bit_count() for a,b in zip(rx[8:-4],tx[8:-4]))
            deliver=bool(valid and seq and crc)
            result["valid_delivered"]+=deliver;result["rejected"]+=not deliver
            result["crc_failures"]+=not crc;result["sequence_failures"]+=not seq
            result["known_payload_errors"]+=errors
            if deliver: result["delivered_payload_errors"]+=errors
    if result["valid_delivered"]!=8 or result["delivered_payload_errors"]!=0:
        raise ValueError(result)
    return result


def main(unit,mode,schedule):
    top={"component":"neon_chase_component","word":"neon_product_decoder","rx":"neon_product_rx"}[unit]
    tb={"component":"tb_chase_component","word":"tb_product_decoder","rx":"tb_product_rx"}[unit]
    files=[*FILES,"rtl/bch256_math.svh","rtl/chase_component.sv"]
    if unit!="component":
        files+=["rtl/rectangle_check.sv","rtl/syndrome_span.sv","rtl/syndrome_span_pipe.sv","rtl/product_decoder.sv"]
    if unit=="rx":
        if schedule!="flat": raise ValueError("The integrated front buffer uses the selected 64-candidate schedule")
        files+=["rtl/llr_rate_fifo.sv","rtl/product_rx.sv"]
    sim=mode=="xsim"
    if sim:
        files += ["sim/"+tb+".sv","tools/wp2_soft_vectors.cpp","neon100g/fec/product.hpp","neon100g/fec/bch.hpp"]
    else:
        files += [TCL,XDC]
    name=f"wp2-soft-word-{schedule}-{mode}" if unit=="word" else f"wp2-soft-{unit}-{mode}"
    work=stage(name,files)
    if sim:
        compiler=os.environ.get("CXX") or shutil.which("g++") or "C:/Xilinx/Vivado/2019.1/tps/mingw/6.2.0/win64.o/nt/bin/g++.exe"
        env=dict(os.environ,PATH=str(Path(compiler).parent)+os.pathsep+os.environ["PATH"])
        binary=work/("vectors.exe" if os.name=="nt" else "vectors")
        subprocess.run([compiler,"-O3","-std=c++14","tools/wp2_soft_vectors.cpp","-o",str(binary)],cwd=work,env=env,check=True)
        subprocess.run([str(binary),schedule],cwd=work,env=env,check=True)
        run_tool(DEFAULT_BIN,"xvlog",["--sv",*[f for f in files if f.endswith(".sv")]],work,"compile.txt")
        bench=tb+"_taper" if unit=="word" and schedule=="taper" else tb
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps",bench,"-s","soft"],work,"elab.txt")
        run_tool(DEFAULT_BIN,"xsim",["soft","-R"],work,"sim.txt")
        log=(work/"sim.txt").read_text(errors="replace")
        marker="NEON_CHASE_SOFT_PASS" if unit=="component" else "NEON_PRODUCT_WORD_PASS"
        hit=re.search(r"^"+marker+r" (.*)$",log,re.M)
        if not hit:
            raise ValueError(log[-1800:])
        data={"source":"Vivado 2019.1 behavioral XSim, terminal C++ comparison",
              "counters":{k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",hit[1])}}
        logs=["compile.txt","elab.txt","sim.txt","soft-components.txt" if unit=="component" else "soft-words.txt"]
        if unit!="component":
            data["terminal_software_crc_from_rtl_capture"]=check_frames(work)
            logs+=["reference-frames.bin","word-capture.txt"]
    else:
        options=[str(int(schedule=="taper"))] if unit=="word" else []
        run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",TCL,"-tclargs",top,*options],work,"native.txt")
        data={"source":"Vivado 2019.1 SLR3 OOC placement and routing","top":top,"metrics":read_metrics(work),
              "register_paths":dict(x.split(" ",1) for x in (work/"internal-paths.txt").read_text().splitlines())}
        logs=["native.txt","timing.rpt","utilization.rpt","route.rpt","drc.rpt","internal-paths.txt","unit.dcp"]
    if unit!="component": data["candidate_schedule"]=[64,64,32,8] if schedule=="taper" else [64]*4
    publish(name,work,files,logs,data)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("unit",choices=["component","word","rx"])
    p.add_argument("mode",choices=["xsim","ooc"])
    p.add_argument("--schedule",choices=["flat","taper"],default="flat")
    a=p.parse_args()
    main(a.unit,a.mode,a.schedule)

"""Simulate the ordered rate buffer and route the two WP2 building blocks in SLR3."""
import argparse
import json
import re
import shutil
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage
from ooc import read_metrics

RTL="rtl/llr_rate_fifo.sv"
TB="sim/tb_llr_rate_fifo.sv"
TCL="vivado/wp2_unit.tcl"
XDC="vivado/group.xdc"

def publish(name,work,files,logs,result):
    dest=ROOT/"build"/name
    dest.mkdir(parents=True,exist_ok=True)
    for file in files:
        target=dest/file
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(work/file,target)
    for file in logs:
        (dest/file).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(work/file,dest/file)
    (dest/"work.txt").write_text(str(work),encoding="utf-8")
    result["inputs_sha256"]={f:digest(work/f) for f in files}
    result["evidence_sha256"]={f:digest(work/f) for f in logs}
    out=ROOT/"results"/(name+".json")
    tmp=out.with_suffix(".tmp")
    tmp.write_bytes((json.dumps(result,indent=2)+"\n").encode())
    tmp.replace(out)
    print(result,flush=True)

def simulate(banked=False):
    name="wp2-fifo-banked-xsim" if banked else "wp2-fifo-xsim"
    files=[RTL,TB]
    work=stage(name,files)
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*files],work,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","tb_llr_banked_fifo" if banked else "tb_llr_rate_fifo","-s","buffer"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["buffer","-R"],work,"sim.txt")
    log=(work/"sim.txt").read_text(errors="replace")
    row=re.search(r"NEON_LLR_FIFO_PASS (ticks=\d+ .*?write112=\d+)",log)
    if row is None:
        raise ValueError(log[-1800:])
    counters={k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",row[1])}
    publish(name,work,files,["compile.txt","elab.txt","sim.txt"],
            {"source":"Vivado 2019.1 behavioral XSim, ordered four-LLR symbols",
             "counters":counters,"symbol_mismatches":0,"same_address_collisions":0,
             "input_chunks_max":28,"output_chunks_max":26,"chunk_bits":64,"dp_symbols_per_chunk":4,
             "bank_rows":512,"downstream_stall_cycles":[64,120],"repeated_stall_run_cycles":[64,576],
             "repeat_rounds":4,"full_speed_input_bursts_cycles":[534,1000],"overload_stall_cycles":900})

def route(unit):
    from wp2_locator import RTL as LOCATOR, TABLES
    top="neon_llr_rate_fifo" if unit=="fifo" else "neon_bch256_locator"
    files=[*([RTL] if unit=="fifo" else [LOCATOR,*TABLES]),TCL,XDC]
    name=f"wp2-{unit}-ooc"
    work=stage(name,files)
    run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",TCL,"-tclargs",top],work,"native.txt")
    metrics=read_metrics(work)
    summary=dict(x.split(" ",1) for x in (work/"internal-paths.txt").read_text().splitlines())
    for key in ("setup_slack_ns","hold_slack_ns"):
        summary[key]=float(summary[key])
    geometry=(metrics["uram"],metrics["bram36_equivalent"],metrics["dsp"])
    publish(name,work,files,["timing.rpt","utilization.rpt","route.rpt","drc.rpt",
            "internal-paths.txt","unit.dcp","native.txt"],
            {"source":"Vivado 2019.1 submodule OOC placement and routing","top":top,
             "expected_memory_and_dsp":geometry==((16,12,0) if unit=="fifo" else (0,0,0)),
             "part":"xcvu13p-flga2577-2-i","clock_ns":3.2,"metrics":metrics,"register_paths":summary})

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("fifo-xsim","fifo-banked-xsim","fifo-route","locator-route"))
    mode=p.parse_args().mode
    if mode in ("fifo-xsim","fifo-banked-xsim"):
        simulate(mode=="fifo-banked-xsim")
    else:
        route(mode.split("-")[0])

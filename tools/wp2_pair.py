"""Check both outputs against enumerated error positions and measure the routed candidate pair."""
import argparse
from common import DEFAULT_BIN, ROOT, run_tool, stage
from ooc import read_metrics
from wp2_hardware import publish, TCL, XDC
from wp2_locator import RTL, TABLES, field, golden, multiply, write_mem

PAIR = "rtl/bch256_chase_pair.sv"
SINGLE = "rtl/bch256_single.mem"
FILES = [RTL, PAIR, *TABLES, SINGLE]


def odd_table():
    table = [255] * 256
    for pos, x in enumerate(field()):
        table[x] = (multiply(multiply(x,x),x) << 8) | pos
    return table


def main(mode):
    if mode == "table":
        write_mem(ROOT / SINGLE, odd_table(), 4)
        return
    sim = mode == "xsim"
    tb = "sim/tb_bch256_chase_pair.sv"
    files = FILES + ([tb] if sim else [TCL, XDC])
    name = "wp2-pair-" + mode
    work = stage(name, files)
    write_mem(work / "generated.mem", odd_table(), 4)
    if (work / SINGLE).read_bytes() != (work / "generated.mem").read_bytes():
        raise ValueError("Stale odd parity ROM")
    if sim:
        write_mem(work / "syndromes.mem", golden(), 5)
        write_mem(work / "tags.mem", [x | (multiply(multiply(x,x),x)<<8) for x in field()] + [0], 4)
        run_tool(DEFAULT_BIN,"xvlog",["--sv",RTL,PAIR,tb],work,"compile.txt")
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","tb_bch256_chase_pair","-s","pair"],work,"elab.txt")
        run_tool(DEFAULT_BIN,"xsim",["pair","-R"],work,"sim.txt")
        if "NEON_CHASE_PAIR_PASS pairs=131072 outputs=262144" not in (work/"sim.txt").read_text(errors="replace"):
            raise ValueError((work/"sim.txt").read_text(errors="replace")[-1500:])
        data={"source":"Vivado 2019.1 XSim, independent weight 0/1/2 enumeration",
              "base_syndromes":131072,"candidate_outputs":262144,"pipeline_cycles":5,"mismatches":0}
        logs=["compile.txt","elab.txt","sim.txt","syndromes.mem","tags.mem"]
    else:
        top="neon_bch256_chase_pair"
        run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",TCL,"-tclargs",top],work,"native.txt")
        data={"source":"Vivado 2019.1 SLR3 submodule OOC","top":top,"metrics":read_metrics(work),
              "register_paths":dict(row.split(" ",1) for row in (work/"internal-paths.txt").read_text().splitlines())}
        logs=["native.txt","timing.rpt","utilization.rpt","drc.rpt","route.rpt","internal-paths.txt","unit.dcp"]
    publish(name,work,files,logs,data)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("table","xsim","ooc"))
    main(p.parse_args().mode)

"""Measure complete local QC check updates with real RAM read/modify/write feedback."""
import argparse
import random
import re
from common import DEFAULT_BIN, run_tool, stage
from wp2_hardware import XDC, publish
from wp2_qc_lane import oracle, packed

RTL=["rtl/qc_min_sum_lane.sv","rtl/qc_local_tile.sv"]
MAPPING=("fabric","block","ultra")


def vectors(work):
    rng=random.Random(0x716ed)
    rows={}
    with (work/"tile.txt").open("w",encoding="ascii",newline="\n") as out:
        for sweep in range(16):
            for address in range(32):
                if sweep and (address+sweep)%5:
                    continue
                cells=[]
                for lane in range(8):
                    a,b=sorted([rng.randrange(8),rng.randrange(8)])
                    state=(rng.getrandbits(28+address%2)<<11)|(rng.randrange(28+address%2)<<6)|(b<<3)|a
                    cells.append(([rng.randint(-42,42) for e in range(29)],state))
                rows[address]=cells
                p=packed([packed(v,7) for v,s in cells],203)
                s=packed([s for v,s in cells],40)
                out.write(f"1 {address} {address%2} {p:x} {s:x}\n")
            for address,cells in rows.items():
                cells[:]=[oracle(v,s,28+address%2) for v,s in cells]
                p=packed([packed(v,7) for v,s in cells],203)
                s=packed([s for v,s in cells],40)
                out.write(f"2 {address} {address%2} {p:x} {s:x}\n")
            out.write("0 0 0 0 0\n"*8)


def run(mode,memory,carry):
    tb="sim/tb_qc_local_tile.sv";tcl="vivado/qc_tile.tcl"
    name=f"wp2-qc-tile-{MAPPING[memory]}-{'carry' if carry else 'inferred'}-{mode}"
    files=RTL+[tb,"tools/wp2_qc_lane.py"] if mode=="xsim" else RTL+[tcl,XDC]
    files+=["tools/wp2_qc_tile.py"]
    work=stage(name,files)
    if mode=="xsim":
        if (memory,carry)!=(0,1): raise ValueError("The arithmetic and feedback regression uses the fabric RAM model")
        vectors(work)
        run_tool(DEFAULT_BIN,"xvlog",["--sv",*RTL,tb],work,"compile.txt")
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","-L","unisims_ver","--timescale","1ns/1ps","tb_qc_local_tile","-s","tile"],work,"elab.txt")
        run_tool(DEFAULT_BIN,"xsim",["tile","-R"],work,"sim.txt")
        if "NEON_QC_TILE_PASS groups=512 lifted_checks=4096" not in (work/"sim.txt").read_text(errors="replace"):
            raise ValueError((work/"sim.txt").read_text(errors="replace")[-1500:])
        data={"source":"Native XSim, eight lifted checks, new and existing contexts, sequential local RAM feedback",
              "groups_checked":512,"checks_checked":4096,"active_edge_updates":4096*(28+29)//2}
        logs=["tile.txt","sim.txt","elab.txt","compile.txt"]
    else:
        run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",tcl,"-tclargs",str(memory),str(carry)],work,"native.txt")
        rpt=(work/"utilization.rpt").read_text(errors="replace")
        def used(label):
            hit=re.search(r"^\|\s*"+label+r"\s*\*?\s*\|\s*([\d,.]+)",rpt,re.M)
            if not hit: raise ValueError("Missing QC tile count "+label)
            return float(hit[1].replace(",",""))
        data={"source":"Native Vivado 2019.1 OOC synthesis of eight local prealigned checks including feedback SRAM",
              "mapping":MAPPING[memory],"explicit_carry":bool(carry),"lanes":8,"bits_read_and_bits_written_per_clock":1944,
              "lut":int(used("CLB LUTs")),"ff":int(used("CLB Registers")),"dsp":int(used("DSPs")),
              "uram":int(used("URAM")),"bram36":used("Block RAM Tile"),"lutram":int(used("LUT as Distributed RAM"))}
        logs=["native.txt","utilization.rpt","hierarchy.rpt","unit.dcp"]
    publish(name,work,files,logs,data)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("synth","xsim"))
    p.add_argument("--memory",choices=MAPPING,default="fabric");p.add_argument("--carry",type=int,choices=(0,1),default=1)
    a=p.parse_args();run(a.mode,MAPPING.index(a.memory),a.carry)

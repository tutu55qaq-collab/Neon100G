"""Measure the fully spatial soft component for the three approved Chase candidate counts."""
import argparse
import re
import shutil
from common import DEFAULT_BIN, ROOT, run_tool, stage
from wp2_pair import FILES
from wp2_hardware import XDC,publish


def main(weak,mode):
    rtl="rtl/spatial_chase.sv"
    tb="sim/tb_spatial_chase.sv"
    tcl="vivado/spatial_cost.tcl"
    base=[*FILES,"rtl/bch256_math.svh",rtl]
    files=base+([tb] if mode=="xsim" else [XDC,tcl])
    name=f"wp2-spatial-{weak}-{mode}"
    work=stage(name,files)
    if mode=="xsim":
        shutil.copyfile(ROOT/"build/wp2-soft-component-xsim/soft-components.txt",work/"soft-components.txt")
        run_tool(DEFAULT_BIN,"xvlog",["--sv",*[f for f in files if f.endswith(".sv")]],work,"compile.txt")
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps",f"tb_spatial_{weak}",
                                      "-s","spatial"],work,"elab.txt")
        run_tool(DEFAULT_BIN,"xsim",["spatial","-R"],work,"sim.txt")
        log=(work/"sim.txt").read_text(errors="replace")
        hit=re.search(r"^NEON_SPATIAL_PASS (.*)$",log,re.M)
        if not hit:
            raise ValueError(log[-1600:])
        data={"source":"Vivado 2019.1 behavioral XSim, consecutive independent soft components","initiation_interval":1,
              **{k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",hit[1])}}
        logs=["compile.txt","elab.txt","sim.txt","soft-components.txt"]
    else:
        run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",tcl,"-tclargs",str(weak)],work,"native.txt")
        report=(work/"spatial-util.rpt").read_text(errors="replace")
        def used(label):
            hit=re.search(r"^\|\s*"+re.escape(label)+r"\s*\*?\s*\|\s*([\d,]+)\s*\|",report,re.M)
            if not hit: raise ValueError("Missing utilization: "+label)
            return int(hit[1].replace(",",""))
        data={"source":"Vivado 2019.1 OOC synthesis before placement","weak":weak,"top":"neon_spatial_chase",
              "lut":used("CLB LUTs"),"ff":used("CLB Registers"),"dsp":used("DSPs"),"candidate_count":1<<weak}
        logs=["native.txt","spatial-util.rpt","spatial-hierarchy.rpt","spatial-synth.dcp"]
    publish(name,work,files,logs,data)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("weak",choices=(3,5,6),type=int)
    p.add_argument("mode",choices=("xsim","synth"))
    a=p.parse_args();main(a.weak,a.mode)

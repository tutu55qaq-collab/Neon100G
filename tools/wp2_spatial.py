"""Measure the fully spatial soft component for the three approved Chase candidate counts."""
import argparse
import re
import shutil
from common import DEFAULT_BIN, ROOT, run_tool, stage
from wp2_pair import FILES
from wp2_hardware import XDC,publish


def main(weak,mode,bounded=False,ranked=False,histogram=False):
    ranked=ranked or histogram
    if ranked and weak!=6: raise ValueError("Ranked synthesis and fixtures use the four-round 64-candidate release")
    bounded=bounded or ranked
    rtl="rtl/spatial_chase.sv"
    tb="sim/tb_spatial_chase.sv"
    tcl="vivado/spatial_cost.tcl"
    base=[*FILES,"rtl/bch256_math.svh","rtl/bch256_softvote.svh","rtl/chase_ranked_rivals.sv","rtl/weak_histogram.sv",rtl]
    if mode=="selector-xsim":
        files=base+["sim/tb_weak_histogram.sv"];name="wp2-weak-hist-xsim";work=stage(name,files)
        run_tool(DEFAULT_BIN,"xvlog",["--sv",*[f for f in files if f.endswith(".sv")]],work,"compile.txt")
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","tb_weak_histogram","-s","order"],work,"elab.txt")
        run_tool(DEFAULT_BIN,"xsim",["order","-R"],work,"sim.txt")
        hit=re.search(r"^NEON_WEAK_HIST_PASS (.+)$",(work/"sim.txt").read_text(errors="replace"),re.M)
        if not hit: raise ValueError("Weak selector regression failed in "+str(work))
        counts={k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",hit[1])}
        if counts!={"components":2560,"ordered_positions":15360,"all_tie_rotations":2048}: raise ValueError(counts)
        publish(name,work,files,["compile.txt","elab.txt","sim.txt"],
                {"source":"Vivado 2019.1 native XSim, independent serial weak-position ordering",**counts})
        return
    files=base+([tb] if mode=="xsim" else [XDC,tcl])
    variant="-hist" if histogram else "-ranked" if ranked else "-bounded" if bounded else ""
    selector_only=mode=="selector-synth"
    if selector_only and not histogram: raise ValueError("The isolated selector target requires --histogram")
    name="wp2-weak-hist-synth" if selector_only else f"wp2-spatial-{weak}{variant}-{mode}"
    work=stage(name,files)
    if mode=="xsim":
        shutil.copyfile(ROOT/"build/wp2-soft-component-xsim/soft-components.txt",work/"soft-components.txt")
        run_tool(DEFAULT_BIN,"xvlog",["--sv",*[f for f in files if f.endswith(".sv")]],work,"compile.txt")
        bench=f"tb_spatial_{weak}"+variant.replace("-","_")
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps",bench,
                                      "-s","spatial"],work,"elab.txt")
        run_tool(DEFAULT_BIN,"xsim",["spatial","-R"],work,"sim.txt")
        log=(work/"sim.txt").read_text(errors="replace")
        hit=re.search(r"^NEON_SPATIAL_PASS (.*)$",log,re.M)
        if not hit:
            raise ValueError(log[-1600:])
        data={"source":"Vivado 2019.1 behavioral XSim, consecutive independent soft components","initiation_interval":1,
              **{k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",hit[1])}}
        if bounded:
            if "NEON_BOUNDED_VOTE_PASS cases=205320" not in log: raise ValueError("Incomplete metric cross-product")
            data["exhaustive_soft_vote_cases"]=205320
        logs=["compile.txt","elab.txt","sim.txt","soft-components.txt"]
    else:
        top="neon_weak_histogram" if selector_only else "neon_spatial_chase"
        run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",tcl,"-tclargs",str(weak),
                                      str(int(bounded)),str(int(ranked)),str(int(histogram)),top],work,"native.txt")
        report=(work/"spatial-util.rpt").read_text(errors="replace")
        def used(label):
            hit=re.search(r"^\|\s*"+re.escape(label)+r"\s*\*?\s*\|\s*([\d,]+)\s*\|",report,re.M)
            if not hit: raise ValueError("Missing utilization: "+label)
            return int(hit[1].replace(",",""))
        data={"source":"Vivado 2019.1 OOC synthesis before placement","weak":weak,"top":top,
              "lut":used("CLB LUTs"),"ff":used("CLB Registers"),"dsp":used("DSPs"),"candidate_count":1<<weak}
        logs=["native.txt","spatial-util.rpt","spatial-hierarchy.rpt","spatial-synth.dcp"]
    data["bounded_feedback_arithmetic"]=bounded
    data["shared_descriptor_order"]=ranked
    data["weak_position_histogram"]=histogram
    publish(name,work,files,logs,data)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("weak",choices=(3,5,6),type=int)
    p.add_argument("mode",choices=("xsim","synth","selector-xsim","selector-synth"))
    p.add_argument("--bounded",action="store_true",help="Use the bit-exact six-bit feedback path")
    p.add_argument("--ranked",action="store_true",help="Share the cost order across all 256 soft outputs")
    p.add_argument("--histogram",action="store_true",help="Use local reliability counts to determine the six weak coordinates")
    a=p.parse_args();main(a.weak,a.mode,a.bounded,a.ranked,a.histogram)

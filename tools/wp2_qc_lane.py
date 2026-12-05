"""Measure a real compressed-state normalized min-sum check at degrees 28 and 29."""
import argparse
import random
import re
from common import DEFAULT_BIN,run_tool,stage
from ooc import read_metrics
from wp2_hardware import XDC,publish

RTL=["rtl/qc_min_sum_lane.sv","rtl/qc_check_array.sv"]


def packed(values,width):
    return sum((int(x)&((1<<width)-1))<<(width*i) for i,x in enumerate(values))


def oracle(posterior,old,n):
    m1,m2,arg=old&7,(old>>3)&7,(old>>6)&31
    q=posterior.copy()
    for e in range(n):
        magnitude=m2 if e==arg else m1
        q[e]-= -magnitude if old&(1<<(11+e)) else magnitude
    clamp=lambda x:min(7,(3*x+2)//4)
    norms=[clamp(abs(v)) for v in q[:n]]
    a,b=sorted(norms)[:2]
    state=a+(b<<3)+(norms.index(a)<<6)
    updated=posterior.copy()
    for e in range(n):
        others=q[:e]+q[e+1:n]
        mag=clamp(min(abs(v) for v in others))
        neg=sum(v<0 for v in others)%2
        updated[e]=q[e]+(-mag if neg else mag)
        state|=neg<<(11+e)
    return updated,state


def main(mode,lanes,six_bit=False,shared=False,carry=False):
    if (shared or carry) and not six_bit: raise ValueError("The selected check uses six-bit posterior storage")
    mapping={0:"",1:"carry-",2:"magnitude-",3:"selected-"}[carry]
    name=f"wp2-qc-{lanes}-check-"+("sixbit-local-" if six_bit else "")+("shared-" if shared else mapping)+mode
    tb="sim/tb_qc_check.sv";tcl="vivado/qc_check.tcl"
    files=RTL+([tb] if mode=="xsim" else [XDC,tcl])+["tools/wp2_qc_lane.py"]
    work=stage(name,files)
    if mode=="xsim":
        if lanes!=1: raise ValueError("The independent equality test operates per check")
        rng=random.Random(0x514336)
        with (work/"checks.txt").open("w",encoding="ascii",newline="\n") as f:
            for k in range(8192):
                n=28+(k&1)
                p=[rng.randint(-42,42) for _ in range(29)] if k>=256 else [((k//2)%19)-9]*29
                a,b=sorted((rng.randrange(8),rng.randrange(8)))
                old=0 if k<256 else (rng.getrandbits(n)<<11)|(rng.randrange(n)<<6)|(b<<3)|a
                if six_bit and k>=256:
                    for e in range(29):
                        if e<12: p[e]=rng.randint(-31,31)
                        else:
                            magnitude=(b if (old>>6)&31==e else a) if e<n else 0
                            term=-magnitude if old&(1<<(11+e)) else magnitude
                            p[e]=rng.randint(-21,21)+term
                new,s=oracle(p,old,n)
                if six_bit: new=[max(-31,min(31,v)) for v in new]
                f.write(f"{n==29:d} {packed(p,7):x} {old:x} {packed(new,7):x} {s:x}\n")
        run_tool(DEFAULT_BIN,"xvlog",["--sv",*RTL,tb],work,"compile.txt")
        bench=("tb_qc_check_selected" if carry==3 else "tb_qc_check_local_magnitude" if carry==2 else "tb_qc_check_clamped_carry" if carry else
               "tb_qc_check_shared" if shared else "tb_qc_check_sixbit" if six_bit else "tb_qc_check")
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","-L","unisims_ver","--timescale","1ns/1ps",bench,"-s","unit"],work,"elab.txt")
        run_tool(DEFAULT_BIN,"xsim",["unit","-R"],work,"sim.txt")
        if "NEON_QC_CHECK_PASS checks=8192" not in (work/"sim.txt").read_text(errors="replace"): raise ValueError("QC lane comparison failed")
        logs=["checks.txt","compile.txt","elab.txt","sim.txt"]
        data={"source":"Native XSim vs direct leave-one-out check computation",
              "checks":8192,"active_edges_checked":4096*(28+29),"compressed_state_bits":40}
    else:
        opts=(["sixbit"] if six_bit else [])+(["shared"] if shared else [mapping.rstrip("-")] if carry else [])
        run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",tcl,"-tclargs",str(lanes),mode,*opts],work,"native.txt")
        logs=["native.txt","utilization.rpt","hierarchy.rpt","unit.dcp"]
        if mode=="ooc":
            metrics=read_metrics(work);logs.extend(["route.rpt","timing.rpt","drc.rpt","internal.txt"])
            timing={}
            for row in (work/"internal.txt").read_text().splitlines():
                which,slack,start,end=row.split();timing[which]={"slack_ns":float(slack),"from":start,"to":end}
            data={"source":"Vivado 2019.1 SLR3 OOC placement and routing","lanes":lanes,"metrics":metrics,"internal":timing}
        else:
            rpt=(work/"utilization.rpt").read_text(errors="replace")
            def used(label):
                hit=re.search(r"^\|\s*"+label+r"\s*\*?\s*\|\s*([\d,]+)",rpt,re.M)
                if not hit: raise ValueError("Missing QC utilization "+label)
                return int(hit[1].replace(",",""))
            data={"source":"Vivado 2019.1 OOC synthesis of independent check columns with independent data",
                  "lanes":lanes,"lut":used("CLB LUTs"),"ff":used("CLB Registers"),"dsp":used("DSPs")}
    if six_bit: data.update(posterior_magnitude_limit=31,high_degree_operand_banks=12,shared_signed_messages=shared,
                            explicit_clamped_carry=bool(carry),saturating_input_lut=carry==2)
    if carry==3: data['selected_carry_and_six_bit_rank']=True
    publish(name,work,files,logs,data)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("xsim","synth","ooc"));p.add_argument("--lanes",type=int,choices=(1,8),default=1)
    p.add_argument("--six-bit",action="store_true")
    mapping=p.add_mutually_exclusive_group()
    mapping.add_argument("--shared-signed",action="store_true")
    mapping.add_argument("--clamped-carry",dest="carry",action="store_const",const=1)
    mapping.add_argument("--local-magnitude",dest="carry",action="store_const",const=2)
    mapping.add_argument("--selected-carry",dest="carry",action="store_const",const=3)
    p.set_defaults(carry=0)
    a=p.parse_args();main(a.mode,a.lanes,a.six_bit,a.shared_signed,a.carry)

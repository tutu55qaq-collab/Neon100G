"""Verify the sixth-pass all-zero decision against independently computed GF(1024) syndromes."""
import json
from statistics import NormalDist
import subprocess
from common import ROOT,DEFAULT_BIN,stage,run_tool,digest
from wp2_compare import build
from wp2_hardware import publish


def main():
    driver="tools/wp2_qc_profile.cpp";source,model,env,exe=build([driver],driver=driver)
    subprocess.run([str(exe),str(1/NormalDist().inv_cdf(.9835)),"28570723","6","0","1","1"],
                   cwd=model,env=env,stderr=subprocess.DEVNULL,check=True)
    simple=json.loads((ROOT/"results/wp2-qc-adaptive.json").read_bytes())
    strict=json.loads((ROOT/"results/wp2-qc-outer-stop.json").read_bytes())
    ref=next(r[-2] for p in simple["points"] if not p["clip"] and p["target"]==.0165 for r in p["observations"] if r[0]==28570723)
    want=next(r[-1] for p in strict["points"] if p["target"]==.0165 and p["sixth_outer_condition"]=="all_57_zero_syndromes"
              for r in p["observations"] if r[0]==28570723)
    tag=[];a=b=1
    def advance(x):return (2*x)^(0x409 if x&512 else 0)
    for _ in range(1023):
        tag.append(a|(b<<10));a=advance(a);b=advance(advance(advance(b)))
    masks=[sum(1<<j for j,x in enumerate(tag) if x>>k&1) for k in range(20)]
    raw=(model/"outer.bin").read_bytes()
    name="wp2-qc-outer-zero-probe-xsim";tb="sim/tb_qc_outer_probe.sv";rtl="rtl/qc_outer_probe.sv"
    files=[rtl,"rtl/qc_outer_masks.svh",tb,"tools/wp2_qc_probe.py",*source]
    work=stage(name,files);binary=bytes.maketrans(bytes((0,1)),b"01")
    nonzero_words=0;saved=0
    with (work/"probes.txt").open("w",encoding="ascii",newline="\n") as f:
        for w in range(255):
            bits=raw[58112*w:58112*(w+1)];failed=False
            for off in range(0,58112,1023):
                data=int(bits[off:off+1023].translate(binary)[::-1],2)
                nonzero=any((data&m).bit_count()%2 for m in masks)
                failed|=nonzero;f.write(f"{data:x} {int(nonzero)}\n")
            actual=6 if ref[w]=="7" and not failed else int(ref[w])
            if actual!=int(want[w]): raise ValueError("Early-stop verdict differs from full noisy replay")
            if w==5 and (not failed or actual!=7): raise ValueError("Required witness skipped pass seven")
            nonzero_words+=failed;saved+=actual<int(ref[w])
    run_tool(DEFAULT_BIN,"xvlog",["--sv",rtl,tb],work,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","tb_qc_outer_probe","-s","probe"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["probe","-R"],work,"sim.txt")
    if f"NEON_OUTER_PROBE_PASS constituents=14535 nonzero_words={nonzero_words}" not in (work/"sim.txt").read_text(errors="replace"):
        raise ValueError((work/"sim.txt").read_text(errors="replace")[-1200:])
    publish(name,work,files,["probes.txt","compile.txt","elab.txt","sim.txt"],
            dict(source="XSim from actual sixth-pass hard constituents, independent GF syndromes and per-word seven-pass software comparison",
                 noise_seed=28570723,words=255,constituents=14535,nonzero_words=nonzero_words,avoided_seventh_passes=saved,
                 word_five_requires_seven=True,verdict_mismatches=0,input_llr_sha256=digest(model/"channel.bin")))


if __name__=="__main__":main()

"""Check the native DSP48E2 data path and audit the primitive mapping after synthesis."""
import json
import re
import shutil
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage

def archive(work,out):
    if (out["dsp48e2"],out["lut"])!=(3,0):
        raise ValueError("Standalone complex multiplier failed the three-DSP, zero-LUT requirement")
    if digest(work/"product.rpt")!=out["utilization_sha256"]:
        raise ValueError("Standalone multiplier utilization report checksum")
    evidence=ROOT/"build/wp1-hard-product-local-c"
    evidence.mkdir(parents=True,exist_ok=True)
    logs=("compile.txt","elab.txt","sim.txt","synth.txt","product.rpt")
    for name in logs:
        shutil.copyfile(work/name,evidence/name)
    out["evidence_sha256"]={name:digest(evidence/name) for name in logs}
    (ROOT/"results/wp1-hard-product-local-c.json").write_bytes((json.dumps(out,indent=2)+"\n").encode())

def main():
    files=["rtl/dsp_complex.sv","sim/tb_dsp_cmul.sv","vivado/hard_product.tcl"]
    work=stage("hard-product",files)
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*files[:2],str(DEFAULT_BIN.parent/"data/verilog/src/glbl.v")],work,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","-L","unisims_ver","tb_dsp_cmul","glbl","-s","cmul"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["cmul","-R"],work,"sim.txt")
    if "NEON_HARD_CMUL_PASS products=8192" not in (work/"sim.txt").read_text(errors="replace"):
        raise ValueError((work/"sim.txt").read_text(errors="replace")[-2000:])
    run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",files[2]],work,"synth.txt")
    log=(work/"synth.txt").read_text(errors="replace")
    counts=re.search(r"^NEON_HARD_PRODUCT (\d+) (\d+) (\d+)",log,re.M)
    config=re.findall(r"^NEON_DSP_CONFIG (\S+) (\d+) (\d+) (\d+) (\d+)",log,re.M)
    if not counts or sorted(config)!=[("AD","1","1","0","0")]+[("AD","1","1","1","1")]*2:
        raise ValueError(f"Unexpected DSP mapping {config}")
    values=list(map(int,counts.groups()))
    out={"source":"Vivado 2019.1 XSim UNISIM and OOC synthesis","products_compared":8192,
         "latency":5,"dsp48e2":values[0],"lut":values[1],"ff":values[2],"amultsel_ad_mreg_preg_creg":config,
         "inputs_sha256":{name:digest(ROOT/name) for name in files},"utilization_sha256":digest(work/"product.rpt")}
    archive(work,out)
    print(out,flush=True)

if __name__=="__main__":
    main()

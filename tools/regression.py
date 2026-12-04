"""Generate independent vectors and verify both RTL groups and the raw-sample cursor in XSim."""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys
from common import DEFAULT_BIN, GROUP_RTL, ROOT, digest, run_tool, stage
sys.path.insert(0,str(ROOT))
from neon100g.service import summary
from sim.vectors import generate

def check_fifo_grants(bin_dir, work, model):
    run_tool(bin_dir,"xelab",["--mt","2","--timescale","1ns/1ps","tb_fifo_grant","-s","neon_fifo"],
             work,"fifo-elaborate.txt")
    run_tool(bin_dir,"xsim",["neon_fifo","-R"],work,"fifo-simulation.txt")
    log = (work/"fifo-simulation.txt").read_text(errors="replace")
    repaid = [tuple(map(int,row)) for row in re.findall(
        r"^NEON_REPAID stopped=(\d+) recovery=(\d+) last=(\d+)",log,re.M)]
    if repaid != [(2,17,108),(64,534,104),(120,1000,112)] or "NEON_FIFO_PASS phases=25 grants=4" not in log:
        raise ValueError("FIFO grant coverage or recovery bound failed")
    observed = {int(run): dict(zip(("dropped_raw_beats","ending_samples_per_adc","peak_samples_per_adc"),
                                   (int(drops),int(end),int(peak))))
                for run,drops,end,peak in re.findall(
                    r"^NEON_FIFO running=(\d+) drops=(\d+) ending=(\d+) peak=(\d+)",log,re.M)}
    for run,name in ((576,"stop64_run576_1000"),(256,"overload_stop64_run256_1000")):
        counts = observed[run]
        if any(value != model[name][key] for key,value in counts.items()):
            raise ValueError(f"FIFO grant / service-model discrepancy for 64/{run}")
    inputs = ("rtl/sample_quota.sv","sim/tb_fifo_grant.sv","neon100g/service.py","tools/regression.py")
    return {"source":"Vivado 2019.1 XSim grant RTL; testbench models FIFO occupancy",
            "assumption":"128 new samples per ADC immediately readable on each service beat",
            "depth_in_raw_beats":256, "peak_cursor_states":25, "supported_symbol_grants":[100,104,108,112],
            "isolated_stops":[dict(zip(("stopped","recovery","last_grant"),row)) for row in repaid],
            "rounds_per_repeated_schedule":1000,"repeated_by_run_length":observed,
            "inputs_sha256":{name:digest(ROOT/name) for name in inputs}}

def main(bin_dir):
    sources = list(GROUP_RTL)
    bench = "sim/tb_groups.sv"
    fifo_bench = "sim/tb_fifo_grant.sv"
    work = stage("xsim",sources+[bench,fifo_bench])
    vectors = generate(work)
    run_tool(bin_dir,"xvlog",["--sv",*sources,bench,fifo_bench],work,"compile.txt")
    run_tool(bin_dir,"xelab",["--mt","2","--timescale","1ns/1ps","tb_groups","-s","neon_groups"],
             work,"elaborate.txt")
    run_tool(bin_dir,"xsim",["neon_groups","-R"],work,"simulation.txt")
    log = (work/"simulation.txt").read_text(errors="replace")
    result = re.search(r"^NEON_XSIM_PASS accepted=(\d+) td=(\d+) fde=(\d+)",log,re.M)
    quota = re.search(r"^NEON_QUOTA accepted=(\d+) symbols=(\d+) samples_per_adc=(\d+) phases=25",log,re.M)
    if not result or not quota or any(int(v)!=vectors["accepted_blocks"] for v in result.groups()):
        raise RuntimeError("Native regression did not pass; inspect "+str(work))
    source_files = sources + [bench,"sim/vectors.py","neon100g/equalizer.py","neon100g/service.py"]
    record = {"source":"Vivado 2019.1 XSim behavioral simulation","vectors":vectors,
              "bit_exact_mismatches":0,"td_latency_registers":10,"fde_latency_registers":53,
              "quota":{"accepted_beats":int(quota[1]),"symbols":int(quota[2]),
                       "samples_per_adc":int(quota[3]),"fast_cursor_states":25},
              "inputs_sha256":{s:digest(ROOT/s) for s in source_files}}
    model = summary()
    grant = check_fifo_grants(bin_dir,work,model)
    evidence = ROOT/"build/xsim"
    evidence.mkdir(parents=True,exist_ok=True)
    for name in ("compile.txt","elaborate.txt","simulation.txt","vectors.txt","coefficients.txt",
                 "fifo-elaborate.txt","fifo-simulation.txt"):
        shutil.copyfile(work/name,evidence/name)
    for name,data in (("groups-xsim",record),("service-model",model),("fifo-grant-xsim",grant)):
        out = ROOT/"results"/(name+".json")
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print(result[0],quota[0],sep="\n")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin",type=Path,default=DEFAULT_BIN)
    main(parser.parse_args().bin)

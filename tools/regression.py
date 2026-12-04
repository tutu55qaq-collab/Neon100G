"""Generate independent vectors and verify both RTL groups and the raw-sample cursor in XSim."""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage
sys.path.insert(0,str(ROOT))
from neon100g.service import summary
from sim.vectors import generate

def main(bin_dir):
    sources = [p.relative_to(ROOT).as_posix() for p in sorted((ROOT/"rtl").glob("*.sv"))]
    bench = "sim/tb_groups.sv"
    work = stage("xsim",sources+[bench])
    vectors = generate(work)
    run_tool(bin_dir,"xvlog",["--sv",*sources,bench],work,"compile.txt")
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
    evidence = ROOT/"build/xsim"
    evidence.mkdir(parents=True,exist_ok=True)
    for name in ("compile.txt","elaborate.txt","simulation.txt","vectors.txt","coefficients.txt"):
        shutil.copyfile(work/name,evidence/name)
    for name,data in (("groups-xsim",record),("service-model",summary())):
        out = ROOT/"results"/(name+".json")
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print(result[0],quota[0],sep="\n")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin",type=Path,default=DEFAULT_BIN)
    main(parser.parse_args().bin)

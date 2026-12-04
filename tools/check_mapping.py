"""Measure native synthesis of a single 12-by-12-bit complex multiplier."""
import json
from pathlib import Path
import re
import argparse
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bin",type=Path,default=DEFAULT_BIN)
    args=parser.parse_args()
    files=["rtl/complex_mul.sv","vivado/product_check.tcl"]
    work=stage("product",files)
    run_tool(args.bin,"vivado",["-mode","batch","-nolog","-nojournal","-source","vivado/product_check.tcl"],
             work,"native.txt")
    match=re.search(r"^NEON_COMPLEX_DSP (\d+)\s*$",(work/"native.txt").read_text(errors="replace"),re.M)
    if not match or int(match[1])!=3:
        raise ValueError("No native three-DSP result")
    record={"source":"Vivado 2019.1 out-of-context synthesis","part":"xcvu13p-flga2577-2-i",
            "operand_width_bits":[12,12],"dsp48e2":int(match[1]),
            "inputs_sha256":{f:digest(work/f) for f in files}}
    (ROOT/"results/product-synth.json").write_bytes((json.dumps(record,indent=2)+"\n").encode("utf8"))
    print(match[0].strip())

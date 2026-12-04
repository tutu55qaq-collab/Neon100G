"""Route one or both independent eight-symbol compute groups on an XCVU13P."""
import argparse
import json
from pathlib import Path
import re
import shutil
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage

def read_metrics(work):
    timing = (work / "timing.rpt").read_text(errors="replace")
    pattern = (r"WNS\(ns\)\s+TNS\(ns\)[^\n]*\n\s*[-\s]+\n\s*"
               r"([-\d.]+)\s+([-\d.]+)\s+(\d+)\s+(\d+)\s+"
               r"([-\d.]+)\s+([-\d.]+)\s+(\d+)\s+(\d+)\s+"
               r"([-\d.]+)\s+([-\d.]+)\s+(\d+)\s+(\d+)")
    row = re.search(pattern, timing)
    if not row:
        raise ValueError("Missing Vivado timing summary")
    names = ("wns_ns","tns_ns","setup_fail","setup_endpoints","whs_ns","ths_ns",
             "hold_fail","hold_endpoints","wpws_ns","tpws_ns","pulse_fail","pulse_endpoints")
    metrics = {k: (float(v) if k.endswith("_ns") else int(v)) for k, v in zip(names, row.groups())}
    util = (work / "utilization.rpt").read_text(errors="replace")
    for label, key in (("CLB LUTs","lut"),("CLB Registers","ff"),("DSPs","dsp"),
                       ("Block RAM Tile","bram36_equivalent"),("URAM","uram")):
        line = re.search(r"^\|\s*" + re.escape(label) + r"\s*\|\s*([\d,.]+)\s*\|",util,re.M)
        if not line:
            raise ValueError(f"Missing {label} in utilization report")
        metrics[key] = float(line[1].replace(",","")) if key.startswith("bram") else int(line[1].replace(",",""))
    route = (work / "route.rpt").read_text(errors="replace")
    for label, key in (("# of routable nets","routable_nets"),("# of fully routed nets","routed_nets"),
                       ("# of nets with routing errors","route_errors")):
        match = re.search(re.escape(label) + r"\.*\s*:\s*([\d,]+)",route,re.I)
        if not match:
            raise ValueError(f"Missing {label} in route report")
        metrics[key] = int(match[1].replace(",",""))
    place = (work / "placement.txt").read_text()
    if f"DSP_COUNT {metrics['dsp']}\n" not in place or "DSP_SLR SLR3" not in place:
        raise ValueError("Physical DSP location evidence does not match utilization")
    metrics["dsp_slr"] = "SLR3"
    return metrics

def build(group, bin_dir):
    top = "neon_" + group + "_group"
    rtl = [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "rtl").glob("*.sv"))]
    sources = rtl + ["vivado/group.xdc","vivado/group.tcl"]
    work = stage(group, sources)
    shutil.copyfile(work / "vivado/group.xdc", work / "group.xdc")
    run_tool(bin_dir,"vivado",["-mode","batch","-nolog","-nojournal","-source",
                               "vivado/group.tcl","-tclargs",top],work,"native.txt")
    metrics = read_metrics(work)
    result = {"source":"Vivado 2019.1 out-of-context placement and routing", "part":"xcvu13p-flga2577-2-i",
              "top":top, "clock_ns":3.2, "new_dp_symbols_per_accepted_beat":8,
              "active_clock_region":"SLR3", "metrics":metrics,
              "inputs_sha256":{file:digest(work/file) for file in sources},
              "report_sha256":{file:digest(work/file) for file in ("timing.rpt","utilization.rpt","route.rpt","drc.rpt")}}
    evidence = ROOT / "build" / group
    evidence.mkdir(parents=True,exist_ok=True)
    for file in ("native.txt","placement.txt","timing.rpt","utilization.rpt","route.rpt","drc.rpt"):
        shutil.copyfile(work/file,evidence/file)
    (evidence/"work.txt").write_text(str(work),encoding="utf-8")
    dest = ROOT / "results" / (group + "-ooc.json")
    dest.parent.mkdir(exist_ok=True)
    tmp = dest.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    tmp.replace(dest)
    print(f"{top} {metrics}",flush=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups",nargs="+",choices=("td7","fde32"))
    parser.add_argument("--bin",type=Path,default=DEFAULT_BIN)
    args = parser.parse_args()
    for group in args.groups:
        build(group,args.bin)

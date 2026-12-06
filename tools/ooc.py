"""Route one or both independent eight-symbol compute groups on an XCVU13P."""
import argparse
import json
from pathlib import Path
import re
import shutil
from common import DEFAULT_BIN, GROUP_RTL, MIXED_RTL, ROOT, digest, run_tool, stage

def read_metrics(work, allowed_slrs=(3,)):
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
    regions = {}
    for label,key in (("CLB LUTs","lut"),("CLB Registers","ff"),("DSPs","dsp"),
                      ("Block RAM Tile","bram36_equivalent"),("URAM","uram")):
        rows = [[c.strip() for c in line.split("|")[1:-1]] for line in util.splitlines() if line.startswith("|")]
        counts = next((row[1:5] for row in rows if len(row)==9 and row[0]==label),None)
        if counts is None:
            raise ValueError(f"Missing per-SLR counts for {label}")
        number = float if key=="bram36_equivalent" else int
        values = [number(x.replace(",","")) for x in counts]
        if sum(values)!=metrics[key] or any(value for i,value in enumerate(values) if i not in allowed_slrs):
            raise ValueError(f"{label} distribution outside SLRs {allowed_slrs}: {values}")
        regions[key] = values
    metrics["physical_counts_slr0_to_slr3"] = regions
    metrics["dsp_slr"] = "SLR3" if allowed_slrs==(3,) else [i for i,n in enumerate(regions['dsp']) if n]
    drc = (work / "drc.rpt").read_text(errors="replace")
    total = re.search(r"Violations found:\s*([\d,]+)", drc)
    rules = re.findall(r"^\|\s*([A-Z][\w-]*-\d+)\s*\|\s*([^|]+?)\s*\|[^|]+\|\s*([\d,]+)\s*\|", drc, re.M)
    violations = {rule: {"severity": severity, "count": int(count.replace(",", ""))}
                  for rule, severity, count in rules}
    if total:
        count = int(total[1].replace(",", ""))
    elif re.search(r"No (?:DRC )?violations (?:were )?found", drc, re.I):
        count = 0
    else:
        raise ValueError("Missing DRC summary")
    if sum(rule["count"] for rule in violations.values()) != count:
        raise ValueError("DRC rules do not account for the reported total")
    metrics["drc_violations"] = count
    metrics["drc_by_rule"] = violations
    return metrics

def build(group, bin_dir, label=None):
    top = "neon_" + group + "_group"
    rtl = list(MIXED_RTL if group in ("fde12","fde14","td7_hard") else GROUP_RTL)
    sources = rtl + ["vivado/group.xdc","vivado/group.tcl"]
    work = stage(label or group, sources)
    shutil.copyfile(work / "vivado/group.xdc", work / "group.xdc")
    run_tool(bin_dir,"vivado",["-mode","batch","-nolog","-nojournal","-source",
                               "vivado/group.tcl","-tclargs",top],work,"native.txt")
    record(group,work,label)

def record(group,work,label=None,note=None,source_commit=None):
    top = "neon_" + group + "_group"
    rtl = [p.relative_to(work).as_posix() for p in sorted((work / "rtl").glob("*.sv"))]
    sources = rtl + ["vivado/group.xdc","vivado/group.tcl"]
    label = label or group
    metrics = read_metrics(work)
    result = {"source":"Vivado 2019.1 out-of-context placement and routing", "part":"xcvu13p-flga2577-2-i",
              "top":top, "clock_ns":3.2, "new_dp_symbols_per_accepted_beat":8,
              "active_clock_region":"SLR3", "metrics":metrics,
              "inputs_sha256":{file:digest(work/file) for file in sources},
              "report_sha256":{file:digest(work/file) for file in ("timing.rpt","utilization.rpt","route.rpt","drc.rpt")}}
    if note:
        result["collection_note"] = note
    if source_commit:
        result["source_commit"] = source_commit
    evidence = ROOT / "build" / label
    evidence.mkdir(parents=True,exist_ok=True)
    for file in [*sources, *result["report_sha256"], "native.txt", "group_routed.dcp"]:
        (evidence/file).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(work/file,evidence/file)
    result["routed_checkpoint_sha256"] = digest(evidence/"group_routed.dcp")
    (evidence/"work.txt").write_text(str(work),encoding="utf-8")
    dest = ROOT / "results" / (label + "-ooc.json")
    dest.parent.mkdir(exist_ok=True)
    tmp = dest.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    tmp.replace(dest)
    print(f"{top} {metrics}",flush=True)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups",nargs="+",choices=("td7","fde32","fde12","fde14","td7_hard"))
    parser.add_argument("--bin",type=Path,default=DEFAULT_BIN)
    parser.add_argument("--label",help="Evidence directory for a single named revision")
    args = parser.parse_args()
    if args.label and len(args.groups)!=1:
        parser.error("--label needs one group")
    for group in args.groups:
        build(group,args.bin,args.label)

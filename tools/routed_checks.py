"""Check register-to-register paths independently of the placement of any OOC top port."""
import argparse
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET
from zipfile import ZipFile
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage

def dsp_breakdown(path, top, expected):
    rows = [line.split("|")[1:-1] for line in path.read_text(errors="replace").splitlines()
            if line.startswith("|") and line.rstrip().endswith("|")]
    header = next(row for row in rows if row[0].strip()=="Instance")
    column = [item.strip() for item in header].index("DSP48 Blocks")
    root = next(row for row in rows if row[0].strip()==top)
    root_indent = len(root[0])-len(root[0].lstrip())
    level = root_indent + 2
    # Rebuilt hierarchy can retain or flatten the public ABI wrapper.
    wrapper = next((row for row in rows if row[0].strip()=="core" and
                    len(row[0])-len(row[0].lstrip())==level),None)
    if wrapper is not None and int(wrapper[column])==expected:
        level += 2
    totals = {}
    for row in rows:
        field = row[0]
        if len(field)-len(field.lstrip()) != level or not row[column].strip().isdigit():
            continue
        name = field.strip()
        count = int(row[column])
        if not count:
            continue
        if name.endswith(".forward_fft"):
            part = "forward_ffts"
        elif name.endswith(".inverse_fft"):
            part = "inverse_ffts"
        elif name.endswith(".multiply") and (".frequency_bin[" in name or ".folded_bin[" in name):
            part = "frequency_bin_matrix"
        elif name.endswith(".multiply") and ".coefficient[" in name:
            part = "time_domain_tap_products"
        else:
            part = "other"
        totals[part] = totals.get(part,0)+count
    if sum(totals.values()) != expected or int(root[column]) != expected:
        raise ValueError("Hierarchical DSP count differs from placed utilization")
    return totals

def check(group,bin_dir):
    evidence=ROOT/"build"/group
    dest=ROOT/"results"/(group+"-ooc.json")
    data=json.loads(dest.read_text(encoding="utf8"))
    files = {**data["inputs_sha256"], **data["report_sha256"],
             "group_routed.dcp": data["routed_checkpoint_sha256"]}
    for name, expected in files.items():
        if digest(evidence/name) != expected:
            raise ValueError(f"Stored implementation evidence changed: {name}")
    script="vivado/internal_paths.tcl"
    work = stage(group+"-audit", [script])
    shutil.copyfile(evidence/"group_routed.dcp",work/"group_routed.dcp")
    run_tool(bin_dir,"vivado",["-mode","batch","-nolog","-nojournal","-source",script],
             work,"internal-audit.txt")
    publish_paths(work,evidence,dest,data)

def publish_paths(work,evidence,dest,data):
    with ZipFile(work/"group_routed.dcp") as dcp:
        manifest=ET.fromstring(dcp.read("dcp.xml"))
    metadata={e.tag:e.get("Name") for e in manifest if e.tag in ("Top","Part","OutOfContext","PRODUCT")}
    if (metadata["Top"]!=data["top"] or metadata["Part"]!=data["part"]
            or metadata["OutOfContext"]!="1" or "2019.1" not in metadata["PRODUCT"]):
        raise ValueError("Unexpected native checkpoint manifest")
    fields=dict(line.split(" ",1) for line in (work/"internal-paths.txt").read_text().splitlines())
    fields["opened_design_name"]=fields.pop("design")
    if float(fields.pop("clock_period_ns"))!=data["clock_ns"]:
        raise ValueError("Routed checkpoint clock mismatch")
    for name in ("setup_slack_ns","hold_slack_ns"):
        fields[name]=float(fields[name])
    native_log=(evidence/"native.txt").read_text(errors="replace")
    fields["ooc_port_location_warning"]="[Route 35-198]" in native_log
    data["register_paths"]=fields
    data["routed_checkpoint_sha256"]=digest(work/"group_routed.dcp")
    data["audit_script_sha256"]=digest(work/"vivado/internal_paths.tcl")
    data["audit_report_sha256"]=digest(work/"internal-paths.txt")
    data["hierarchical_utilization_sha256"]=digest(work/"hierarchy.rpt")
    data["dsp_by_function"]=dsp_breakdown(work/"hierarchy.rpt",data["top"],data["metrics"]["dsp"])
    shutil.copyfile(work/"hierarchy.rpt",evidence/"hierarchy.rpt")
    shutil.copyfile(work/"internal-audit.txt",evidence/"internal-audit.txt")
    shutil.copyfile(work/"internal-paths.txt",evidence/"internal-paths.txt")
    tmp=dest.with_suffix(".json.tmp")
    tmp.write_bytes((json.dumps(data,indent=2)+"\n").encode("utf8"))
    tmp.replace(dest)
    print(data["top"],fields,flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups",nargs="+",choices=("td7","fde32","td7-inferred","fde12","fde14","td7_hard"))
    parser.add_argument("--bin",type=Path,default=DEFAULT_BIN)
    args=parser.parse_args()
    for group in args.groups:
        check(group,args.bin)

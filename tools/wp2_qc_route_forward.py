"""Place the measured eight-check fixed-rotation pipeline, including SRAM, entirely in SLR3."""
import json
import shutil
from common import DEFAULT_BIN,ROOT,digest,run_tool,stage
from ooc import read_metrics
from wp2_hardware import publish


def run():
    parent="wp2-qc-forward-1-fabric-ultra-bounded-inferred-synth"
    name="wp2-qc-forward-1-fabric-ultra-bounded-inferred-ooc"
    tcl="vivado/qc_forward_route.tcl";files=[tcl,"tools/wp2_qc_route_forward.py"]
    work=stage(name,files)
    manifest=ROOT/"results"/(parent+".json")
    expected=json.loads(manifest.read_bytes())["evidence_sha256"]["unit.dcp"]
    source=ROOT/"build"/parent/"unit.dcp"
    if digest(source)!=expected: raise ValueError("Selected fixed-rotation synthesis checkpoint changed")
    shutil.copyfile(source,work/"tile-input.dcp")
    run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",tcl],work,"native.txt")
    paths=dict(line.split(" ",1) for line in (work/"internal-paths.txt").read_text().splitlines())
    out={"source":"Vivado 2019.1 SLR3 placement and routing, eight complete QC updates with fixed rotations and retained message SRAM",
         "synthesis_manifest_sha256":digest(manifest),"synthesis_dcp_sha256":expected,"register_paths":paths,"metrics":read_metrics(work)}
    logs=["native.txt","unit.dcp","hierarchy.rpt","utilization.rpt","timing.rpt","route.rpt","drc.rpt",
          "internal-paths.txt","internal-setup.rpt","internal-hold.rpt"]
    publish(name,work,files,logs,out)


if __name__=="__main__":
    run()

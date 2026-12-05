"""Measure twiddle families in the rebuilt transform hierarchy of each physical checkpoint."""
import json
import re
import shutil
from common import ROOT, DEFAULT_BIN, digest, run_tool, stage

def collect(path):
    stack=[]
    groups={}
    all_rows=[l.split("|")[1:-1] for l in path.read_text(errors="replace").splitlines()
              if l.startswith("|") and l.rstrip().endswith("|")]
    header=next(r for r in all_rows if r[0].strip()=="Instance")
    cols={n:header.index(next(x for x in header if x.strip()==n)) for n in ("Total LUTs","SRLs","FFs","DSP48 Blocks")}
    for row in all_rows:
        field=row[0]; name=field.strip()
        if not row[cols["Total LUTs"]].strip().isdigit():continue
        indent=len(field)-len(field.lstrip())
        while stack and stack[-1][0]>=indent:stack.pop()
        stack.append((indent,name))
        if name.startswith("(") or not row[1].strip().startswith("neon_turn32"):continue
        route="/".join(v for _,v in stack)
        direction="inverse" if ".inverse_fft" in route else "forward"
        a=re.search(r"frequency\[(\d+)\]\.rotated_column\[(\d+)\]\.rot$",name)
        b=re.search(r"combine\[(\d+)\]\.rot$",name)
        if a:k=(2 if direction=="inverse" else -1)*int(a[1])*int(a[2])
        elif b:k=-4*int(b[1])
        else:raise ValueError("Unrecognized native twiddle hierarchy: "+route)
        k%=32
        family="identity" if k==0 else "quadrant_nonidentity" if k%8==0 else "eighth_csd" if k%4==0 else "general_dsp"
        stats=groups.setdefault(direction+"_"+family,dict(instances=0,lut=0,srl=0,ff=0,dsp=0))
        stats["instances"]+=1
        for label,key in (("Total LUTs","lut"),("SRLs","srl"),("FFs","ff"),("DSP48 Blocks","dsp")):
            stats[key]+=int(row[cols[label]])
    # A hierarchy may be flattened if a special rotation has become wires or a pure alignment pipe.
    if sum(v["dsp"] for k,v in groups.items() if k.startswith("forward"))!=96:raise ValueError("Forward DSP coverage")
    if sum(v["dsp"] for k,v in groups.items() if k.startswith("inverse"))!=24:raise ValueError("Inverse DSP coverage")
    return groups

def main():
    script="vivado/fft_cost.tcl"
    results={}
    for group in ("fde12","fde14"):
        source=ROOT/"build"/group/"group_routed.dcp"
        meta=json.loads((ROOT/"results"/(group+"-ooc.json")).read_bytes())
        sha=digest(source)
        if sha!=meta["routed_checkpoint_sha256"]:raise ValueError("Checkpoint hash")
        work=stage(group+"-fft-audit",[script])
        shutil.copyfile(source,work/"group_routed.dcp")
        run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",script],work,"fft-audit.txt")
        for file in ("fft-hierarchy.rpt","fft-audit.txt"):
            shutil.copyfile(work/file,source.parent/file)
        results[group]={"checkpoint_sha256":sha,"hierarchy_sha256":digest(work/"fft-hierarchy.rpt"),
                        "twiddles":collect(work/"fft-hierarchy.rpt")}
    data={"source":"Vivado 2019.1, deep hierarchical utilization of the routed checkpoints",
          "note":"Reported twiddle hierarchy includes alignment SRLs and registers. Lower-level LUT sums can include cross-hierarchy combining.",
          "inputs_sha256":{f:digest(ROOT/f) for f in (script,"tools/wp1_fft_cost.py")},"groups":results}
    (ROOT/"results/wp1-fft-cost.json").write_bytes((json.dumps(data,indent=2)+"\n").encode())
    print(results,flush=True)

if __name__=="__main__":
    main()

"""Apply the approved 14-bit gate to a matched routed implementation and XSim corpus."""
import json
from common import ROOT,digest


def revision(label,simname):
    p=ROOT/"results"/(label+"-ooc.json")
    x=ROOT/"results"/simname
    impl=json.loads(p.read_bytes()); sim=json.loads(x.read_bytes())
    build=ROOT/"build"/label
    for f,h in {**impl["report_sha256"],"group_routed.dcp":impl["routed_checkpoint_sha256"]}.items():
        if digest(build/f)!=h:
            raise ValueError("Routed evidence mismatch: "+f)
    for f,h in impl["inputs_sha256"].items():
        if f.startswith("rtl/") and sim["inputs_sha256"].get(f)!=h:
            raise ValueError("XSim and route source mismatch: "+f)
    m=impl["metrics"]; s=impl["register_paths"]; i=sim["fde_widths"].index(14)
    peak=sim["direct_fir_peak_error_lsb"][i]
    tests={"lut":m["lut"]<=34000,"dsp":m["dsp"]<=516,"setup":s["setup_slack_ns"]>=.150,
           "hold":s["hold_slack_ns"]>=.025,"peak_lsb":peak<=2,"simulation":sim["rtl_mismatches"]==0,
           "quantization_evm_percent":sim["direct_fir_evm_percent"][i]<=.149,
           "routing":m["route_errors"]==0 and m["routed_nets"]==m["routable_nets"]}
    return {"label":label,"passed":all(tests.values()),"checks":tests,"lut":m["lut"],"ff":m["ff"],"dsp":m["dsp"],
            "internal_setup_ns":s["setup_slack_ns"],"internal_hold_ns":s["hold_slack_ns"],
            "ooc_setup_ns":m["wns_ns"],"ooc_hold_ns":m["whs_ns"],"route_errors":m["route_errors"],
            "drc_rules":m["drc_by_rule"],"peak_lsb":peak,"quantization_evm_percent":sim["direct_fir_evm_percent"][i],
            "route_sha256":digest(p),"simulation_sha256":digest(x)}


def main():
    baseline=revision("fde14","wp1-xsim.json")
    if not baseline["passed"]:
        raise ValueError("Approved baseline does not reproduce")
    versions=[baseline]
    if (ROOT/"results/fde14-local-c-ooc.json").exists():
        local=revision("fde14-local-c","wp1-xsim-local-c.json")
        versions.append(local)
    deployable=[v for v in versions if v["passed"]]
    selected=deployable[-1]
    current_rtl_in_ooc=json.loads((ROOT/"results"/(selected["label"]+"-ooc.json")).read_bytes())["inputs_sha256"]
    matches_head=all(digest(ROOT/file)==sha for file,sha in current_rtl_in_ooc.items() if file.startswith("rtl/"))
    copies=[4,4,4,2]
    out={"source":"Native Vivado 2019.1 SLR3 OOC and XSim","released":True,"selected":selected["label"],
         "selected_rtl_matches_worktree":matches_head,"candidate_history":versions,"groups_per_slr":copies,
         "symbols_per_slr":[8*c for c in copies],"equalizer_only_luts_per_slr":[selected["lut"]*c for c in copies],
         "equalizer_only_dsps_per_slr":[selected["dsp"]*c for c in copies],"whole_board_routed":False,
         "historical_20k_gate_sha256":digest(ROOT/"results/wp1-gate.json")}
    (ROOT/"results/wp1-release.json").write_bytes((json.dumps(out,indent=2)+"\n").encode())
    print(selected["label"], selected["lut"], selected["dsp"], selected["passed"])


if __name__=="__main__":
    main()

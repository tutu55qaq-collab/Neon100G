"""Evaluate the complete equalizer group gates using the stored native reports and direct FIR reference."""
import json
from common import ROOT, digest
from routed_checks import dsp_breakdown

def evidence(name):
    path=ROOT/"results"/name
    return json.loads(path.read_text()),digest(path)

def hierarchy(path,top,expected_lut):
    rows=[r.split("|")[1:-1] for r in path.read_text(errors="replace").splitlines()
          if r.startswith("|") and r.rstrip().endswith("|")]
    head=next(row for row in rows if row[0].strip()=="Instance")
    col=[x.strip() for x in head].index("Total LUTs")
    root=next(row for row in rows if row[0].strip()==top)
    offset=len(root[0])-len(root[0].lstrip())
    scope=""
    parts={}
    for row in rows:
        if not row[col].strip().isdigit():
            continue
        field=row[0]
        depth=(len(field)-len(field.lstrip())-offset)//2
        name=field.strip()
        if depth==1:
            scope=name
            if scope=="core":
                continue
        elif depth!=2 or scope!="core":
            continue
        if name.endswith(".forward_fft"):
            kind="forward_ffts"
        elif name.endswith(".inverse_fft"):
            kind="inverse_ffts"
        elif ".folded_bin[" in name or ".frequency_bin[" in name:
            kind="named_bin_logic"
        elif ".coefficient[" in name:
            kind="time_domain_multipliers"
        elif name.endswith((".sum_real",".sum_imag")):
            kind="time_domain_sum_trees"
        elif name=="gather":
            kind="input_window"
        else:
            kind="remaining_hierarchy_including_flattened_logic"
        parts[kind]=parts.get(kind,0)+int(row[col])
    excess=sum(parts.values())-expected_lut
    if int(root[col])!=expected_lut or excess<0:
        raise ValueError(f"Unaccounted hierarchical LUTs in {top}: {parts}")
    if excess:
        if "cross-hierarchy LUT combining" not in path.read_text(errors="replace"):
            raise ValueError("Hierarchical sum differs without a LUT combining note")
        parts["cross_hierarchy_lut_combining_adjustment"]=-excess
    return parts

def main():
    sim,simsha=evidence("wp1-xsim.json")
    direct,directsha=evidence("wp1-precision.json")
    search,searchsha=evidence("wp1-scale-search.json")
    unit,unitsha=evidence("wp1-hard-product.json")
    rotation,rotsha=evidence("wp1-fft-cost.json")
    assert direct["data_vector_sha256"]==sim["input_vector_sha256"]
    hashes={"wp1-xsim.json":simsha,"wp1-precision.json":directsha,"wp1-scale-search.json":searchsha,
            "wp1-hard-product.json":unitsha,"wp1-fft-cost.json":rotsha}
    rows={}; capacities={}
    for group in ("fde32","fde12","fde14","td7","td7_hard"):
        filename=group+"-ooc.json"
        placed,hashes[filename]=evidence(filename)
        m=placed["metrics"]; p=placed["register_paths"]
        if "capacity_SLR3_lut_dsp_uram_bram" in p:
            observed={f"SLR{i}":dict(zip(("lut","dsp","uram","bram36"),
                      map(int,p[f"capacity_SLR{i}_lut_dsp_uram_bram"].split()))) for i in range(4)}
            if capacities and capacities!=observed:
                raise ValueError("SLR site inventory differs between routed checkpoints")
            capacities=observed
        physical=ROOT/"build"/group
        report=physical/"hierarchy.rpt"
        native=(physical/"group_routed.dcp").is_file()
        if not native and group not in ("fde32","td7"):
            raise FileNotFoundError(f"Missing new routed checkpoint for {group}")
        if native:
            for f,sha in placed["report_sha256"].items():
                if digest(physical/f)!=sha:
                    raise ValueError(f"Routed evidence changed: {group}/{f}")
            if digest(physical/"group_routed.dcp")!=placed["routed_checkpoint_sha256"] or digest(report)!=placed["hierarchical_utilization_sha256"]:
                raise ValueError("Routed hierarchy/checkpoint checksum mismatch")
        row={"lut":m["lut"],"ff":m["ff"],"dsp":m["dsp"],"uram":m["uram"],"bram36":m["bram36_equivalent"],
             "internal_wns_ns":p["setup_slack_ns"],
             "internal_whs_ns":p["hold_slack_ns"],"ooc_wns_ns":m["wns_ns"],"ooc_whs_ns":m["whs_ns"],
             "routed_nets":m["routed_nets"],"routable_nets":m["routable_nets"],"route_errors":m["route_errors"],
             "drc_violations":m["drc_violations"],"drc_by_rule":m["drc_by_rule"],
             "local_native_checkpoint_rehashed":native,
             "lut_by_report_hierarchy":hierarchy(report,placed["top"],m["lut"]) if native else None,
             "dsp_by_report_hierarchy":dsp_breakdown(report,placed["top"],m["dsp"]) if native else placed["dsp_by_function"],
             "replication_14_groups_lut":14*m["lut"],"replication_14_groups_dsp":14*m["dsp"]}
        if group in ("fde12","fde14"):
            idx=sim["fde_widths"].index(int(group[3:]))
            peak=sim["direct_fir_peak_error_lsb"][idx]
            evm=sim["direct_fir_evm_percent"][idx]
            change=evm-direct["baseline"]["evm_percent"]
            rot=rotation["groups"][group]
            if rot["checkpoint_sha256"]!=placed["routed_checkpoint_sha256"]:
                raise ValueError("Twiddle hierarchy and gate use different checkpoints")
            dsp=row["dsp_by_report_hierarchy"]
            row.update(peak_original_output_lsb=peak,evm_percent=evm,
                       evm_delta_percentage_points=change,evm_relative_change_percent=100*change/direct["baseline"]["evm_percent"])
            row["requirements"]={"twelve_bit_narrowing":group=="fde12","lut":m["lut"]<=20000,"dsp":m["dsp"]<=516,
                                 "hard_multiplier_unit":(unit["dsp48e2"],unit["lut"])==(3,0),
                                 "forward_and_inverse_dsp":dsp.get("forward_ffts",1000)<=108 and dsp.get("inverse_ffts",1000)<=30,
                                 "special_rotations_use_zero_dsp":all(r["dsp"]==0 for k,r in rot["twiddles"].items() if not k.endswith("general_dsp")),
                                 "native_bit_model_agreement":sim["rtl_mismatches"]==0 and sim["blocks_per_candidate"]>=399,
                                 "internal_setup":p["setup_slack_ns"]>=0.150,"internal_hold":p["hold_slack_ns"]>=0.025,
                                 "routing":m["route_errors"]==0 and m["routed_nets"]==m["routable_nets"],
                                 "direct_fir_peak":peak<=2,"evm_delta_under_0p2_percentage_points":change<0.2}
            row["passes_all"]=all(row["requirements"].values())
        rows[group]=row
    if not capacities or sum(v["lut"] for v in capacities.values())!=1728000:
        raise ValueError("Missing XCVU13P full site inventory")
    for row in rows.values():
        row["SLR3_free_after_this_single_group"]={key:capacities["SLR3"][key]-row[key]
                                                 for key in ("lut","dsp","uram","bram36")}
        row["equalizer_only_projection_24_32_24_32"]={
            f"SLR{i}":{"copies":copies,"lut":copies*row["lut"],"dsp":copies*row["dsp"]}
            for i,copies in enumerate((3,4,3,4))}
    data={"source":"Vivado 2019.1 routed SLR3 OOC and native XSim plus independent causal FIR",
          "part":"xcvu13p-flga2577-2-i","clock_mhz":312.5,"dp_symbols_per_accepted_clock":8,
          "routed_device_site_capacity_by_slr":capacities,
          "original_width_radix2_reference":direct["baseline"],"same_input_dp_symbols":sim["new_dp_symbols_per_candidate"],
          "exhaustive_twelve_bit_static_schedules":search["schedules"],"passing_static_schedules":len(search["passing"]),
          "rows":rows,"any_rewritten_fde_passes_all":any(rows[g]["passes_all"] for g in ("fde12","fde14")),
          "input_results_sha256":hashes}
    (ROOT/"results/wp1-gate.json").write_bytes((json.dumps(data,indent=2)+"\n").encode())
    for group,row in rows.items():
        print(group,row["lut"],row["dsp"],row["internal_wns_ns"],row["internal_whs_ns"],row.get("requirements","control"))

if __name__=="__main__":
    main()

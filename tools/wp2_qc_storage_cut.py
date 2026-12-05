"""Synthesize the actual mixed hard-memory macro for complete 256-check posterior banks."""
import argparse
import json
import re
from common import DEFAULT_BIN,ROOT,stage,run_tool
from wp2_hardware import XDC,publish
from wp2_qc_link_banks import allocation


def run(link, messages=False, six_bit=False, helper=0, compact=False, batch_words=0, state38=False):
    rows,edges=allocation()
    if batch_words:
        link=compact=six_bit=messages=True
    if state38 and not batch_words:
        raise ValueError('The 38-bit state uses word-parallel check memory')
    if (messages or six_bit or helper or compact) and not link:
        raise ValueError("Additional hard memories use the 29-bank link layout")
    if link:
        layout=json.loads((ROOT/"results/wp2-qc-link-banks.json").read_bytes())
        widths=layout["bank_widths"]
        slots=layout["posterior_slots_per_bank"] if compact else [29]*29
        depths=[16*s for s in slots]
        ultra=[9+(i<3) for i in range(29)]
    else:
        mapping=[int(x,16)//16 for x in (ROOT/"rtl/qc_column_bank.mem").read_text().splitlines()]
        degree=[sum(any(v==c for v,_ in r) for r in rows) for c in range(256)]
        widths=[max((7*(degree[c]+1)).bit_length()+1 for c in range(256) if mapping[c]==b) for b in range(36)]
        depths=[mapping.count(b)*32 for b in range(36)]
        ultra=[7+(i<12) for i in range(36)]
    name=f"wp2-qc-{'link29' if link else 'column36'}-posterior"
    if compact: name+="-compact"
    if six_bit:
        widths=[min(6,w) for w in widths]
        name+="-sixbit"
    arrays=[(f"post{i}",256*w,d,u) for i,(w,d,u) in enumerate(zip(widths,depths,ultra))]
    if messages:
        name+="-messages"
        arrays.append(("check_messages",40*256,16*29,0))
    if helper:
        name+=f"-plus{helper}"
        # Consecutive lifted windows can straddle a group. These are the two
        # real even/odd read banks, each written only on its own group parity.
        for i,w in enumerate(widths):
            for half in range(2): arrays.append((f"narrow{i}_{half}",helper*w,4*slots[i]*(256//helper)//2,0))
        if messages: arrays.append(("narrow_messages",40*helper,4*29*(256//helper),0))
    if batch_words:
        from wp2_qc_batch_plan import memory
        lifts=8 if batch_words==33 else 16
        arrays=memory(lifts,batch_words,38 if state38 else 40)
        name=f"wp2-qc-batch{batch_words}x{lifts}-post-messages"+('38' if state38 else '')
        depths=[depth for _,_,depth,_ in arrays[:-1]]
    name+="-synth"
    tcl="vivado/qc_storage_cut.tcl"
    files=["rtl/qc_wide_post.sv","rtl/qc_column_bank.mem","results/wp2-qc-base.txt","tools/wp2_qc_storage_cut.py",
           "tools/wp2_qc_link_banks.py","results/wp2-qc-link-banks.json",tcl,XDC]
    if batch_words: files += ["tools/wp2_qc_batch_plan.py","results/wp2-qc-batch-plan.json"]
    work=stage(name,files);n=len(arrays)
    address_width=max((d-1).bit_length() for _,_,d,_ in arrays)
    data_width=max(w for _,w,_,_ in arrays)
    wrapper=["module neon_qc_storage_cut(input wire clk,",f"input wire [{n-1}:0] we,re,input wire [{address_width-1}:0] wa,ra,",
             f"input wire [{data_width-1}:0] wd,output wire [{n-1}:0] read_parity);"]
    for i,(label,width,d,u) in enumerate(arrays):
        aw=(d-1).bit_length()
        wrapper.extend([f"wire [{width-1}:0] q{i};",
            f"neon_qc_wide_post #(.WIDTH({width}),.DEPTH({d}),.ULTRA_SLICES({u})) {label}(",
            f"clk,we[{i}],re[{i}],wa[{aw-1}:0],ra[{aw-1}:0],wd[{width-1}:0],q{i});",
            f"assign read_parity[{i}]=^q{i};"])
    generated="rtl/storage_cut.sv";(work/generated).write_bytes(("\n".join(wrapper+["endmodule",""])).encode())
    run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",tcl],work,"native.txt")
    report=(work/"utilization.rpt").read_text(errors="replace")
    values={}
    for key,label in (("lut","CLB LUTs"),("bram36","Block RAM Tile"),("uram","URAM"),("lutram","LUT as Distributed RAM"),("dsp","DSPs")):
        m=re.search(r"^\|\s*"+label+r"\s*\*?\s*\|\s*([\d,.]+)",report,re.M)
        if not m: raise ValueError("Missing technology-mapped "+label)
        values[key]=float(m[1].replace(",",""))
    publish(name,work,files,[generated,"native.txt","hierarchy.rpt","utilization.rpt","storage.dcp"],
            dict(source="Vivado 2019.1 technology synthesis, all wide-engine posterior banks, independently enabled writes and observable reads",
                 topology="word_parallel_batch" if batch_words else "link29" if link else "column36",widths=widths,depths=depths,hard_mapping=values,
                 posterior_magnitude_limit=31 if six_bit else None,check_message_arrays_included=messages,
                 stored_check_message_bits=(38 if state38 else 40) if messages else None,compacted_lifetimes=compact,
                 wide_contexts=1 if batch_words else 16 if link else 32,words_per_context=batch_words or 1,
                 helper_lanes=helper,helper_contexts=4 if helper else 0,
                 excludes="channel ingress, compute, hard decisions, syndrome check, BCH/CRC and application port"))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--link",action="store_true")
    p.add_argument("--messages",action="store_true");p.add_argument("--six-bit",action="store_true")
    p.add_argument("--helper",type=int,choices=(0,8,16),default=0)
    p.add_argument("--compact",action="store_true")
    p.add_argument("--batch-words",type=int,choices=(17,33),default=0)
    p.add_argument('--state38',action='store_true')
    args=p.parse_args();run(args.link,args.messages,args.six_bit,args.helper,args.compact,args.batch_words,args.state38)

"""Compare the 29-bank forwarding datapath to independent updates of natural-order variables."""
import argparse
import json
import shutil
from common import DEFAULT_BIN,ROOT,digest,run_tool,stage
from wp2_hardware import publish
from wp2_qc_lane import packed,oracle
from wp2_qc_link_banks import allocation
from wp2_qc_full import get_vectors


def run(ooc=False,six_bit=False,compact=False,local=False):
    rtl=["rtl/qc_min_sum_lane.sv","rtl/qc_wide_post.sv","rtl/qc_link_update.sv"]
    name="wp2-qc-link-update"+("-sixbit" if six_bit else "")+("-compact" if compact else "")+("-local" if local else "")+("-ooc" if ooc else "-xsim")
    tb="sim/tb_qc_link_update.sv"; rom="rtl/qc_link_banks.mem"
    files=rtl+[rom,"rtl/qc_link_slots.mem","rtl/qc_link_layout.svh","results/wp2-qc-base.txt","tools/wp2_qc_lane.py","tools/wp2_qc_link_banks.py","tools/wp2_qc_link_update.py"]
    if ooc:
        from wp2_hardware import TCL,XDC
        files+=[TCL,XDC]
    else: files+=[tb]
    layout="results/wp2-qc-local-link-banks.json" if local else "results/wp2-qc-link-banks.json"
    files.append(layout)
    canonical=(rom,"rtl/qc_link_slots.mem","rtl/qc_link_layout.svh")
    if local:
        files+=[s.replace('qc_link','qc_local_link') for s in canonical]+['tools/wp2_qc_local_links.py']
    work=stage(name,files);rows,links=allocation()
    if local:
        for s in canonical: shutil.copyfile(work/s.replace('qc_link','qc_local_link'),work/s)
        codes=[int(s,16) for s in (work/rom).read_text().splitlines()]
        for a in links:
            a['bank']=next(b for b in range(29) if (codes[32*b+a['consumer']]>>35) and (codes[32*b+a['consumer']]>>26)&255==a['column'])
    ledger=json.loads((work/layout).read_bytes())
    if digest(work/rom)!=ledger["rom_sha256"]: raise ValueError("Different link bank plan")
    widths=[6]*29 if six_bit else ledger["bank_widths"]
    width_literal=f"87'h{packed(widths,3):x}"
    cap=31 if six_bit else 0
    if ooc:
        from wp2_payload import route_payload
        body=(work/rtl[-1]).read_text()
        head=body[body.index("module neon_qc_link_update"):body.index(");")+2]
        head=head.replace("module neon_qc_link_update","module neon_qc_link_fixed").replace("WIDTHS={29{3'd7}}","WIDTHS="+width_literal).replace("POSTERIOR_CAP=0",f"POSTERIOR_CAP={cap}")
        wrapper="rtl/qc_link_fixed.sv"
        (work/wrapper).write_bytes((head+f"\n    neon_qc_link_update #(.L(L),.C(C),.WIDTHS(WIDTHS),.POSTERIOR_CAP(POSTERIOR_CAP),.COMPACT({int(compact)}),.LOCAL_WRITES({int(local)})) core(.*);\nendmodule\n").encode())
        route_payload(name,"neon_qc_link_fixed",work,files+[wrapper])
        return
    (work/"link-width.svh").write_text(f"localparam [86:0] WIDTHS={width_literal};\nlocalparam CAP={cap},COMPACT={int(compact)},LOCAL_WRITES={int(local)};\n",encoding="ascii")
    folder=ROOT/"build/wp2-qc-force6-vectors"
    if not (folder/"channel.bin").exists(): folder=get_vectors(False)
    rx=(folder/"channel.bin").read_bytes();terminal=(folder/"outer.bin").read_bytes()
    selected=(0,5);p=[[b if b<128 else b-256 for b in rx[65536*w:65536*(w+1)]] for w in selected]
    by_col={col:min((a for a in links if a["column"]==col),key=lambda a:a["consumer"]) for col in range(256)}
    with (work/"seed.txt").open("w",encoding="ascii",newline="\n") as f:
        for ctx in range(2):
            for col,link in by_col.items():
                producer=link["producer"];shift=rows[producer][link["write_edge"]][1]
                for g in range(32):
                    data=packed([p[ctx][col*256+(8*g+j+shift)%256] for j in range(8)],7)
                    f.write(f"{ctx} {link['bank']} {producer} {g} {data:x}\n")
    order=[sorted((a for a in links if a["consumer"]==r),key=lambda a:a["bank"]) for r in range(29)]
    state={};masked_edges=clamps=0
    with (work/"requests.txt").open("w",encoding="ascii",newline="\n") as requests, (work/"responses.txt").open("w",encoding="ascii",newline="\n") as expected:
        for turn in range(6):
            for r,edges in enumerate(order):
                for ctx in range(2):
                    for g in range(32):
                        result=compressed=0
                        for j in range(8):
                            z=8*g+j
                            idx=[256*a["column"]+(z+rows[r][a["read_edge"]][1])%256 for a in edges]
                            values=[p[ctx][i] for i in idx]+[0]*(29-len(idx))
                            update,msg=oracle(values,state.get((ctx,r,z),0),len(idx))
                            if cap:
                                clamps+=sum(abs(v)>cap for v in update[:len(idx)])
                                update=[max(-cap,min(cap,v)) for v in update]
                            for i,val in zip(idx,update): p[ctx][i]=val
                            state[ctx,r,z]=msg
                            result|=packed(update,7)<<(203*j);compressed|=msg<<(40*j)
                            masked_edges+=len(idx)
                        requests.write(f"{ctx} {r} {g} {int(turn==0)}\n")
                        expected.write(f"{ctx} {r} {g} {len(edges)} {result:x} {compressed:x}\n")
    for ctx,w in enumerate(selected):
        signs=bytes(p[ctx][(257*i)%58112]<0 for i in range(58112))
        if signs!=terminal[w*58112:(w+1)*58112]: raise ValueError("Natural-order oracle differs from independent software decoder")
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*rtl,tb],work,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","-L","unisims_ver","--timescale","1ns/1ps","tb_qc_link_update","-s","links"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["links","-R"],work,"sim.txt")
    marker=f"NEON_LINK_PASS groups=11136 checks=89088 active_edges={masked_edges}"
    log=(work/"sim.txt").read_text(errors="replace")
    if marker not in log: raise ValueError(log[-1200:])
    publish(name,work,files,["link-width.svh","seed.txt","requests.txt","responses.txt","compile.txt","elab.txt","sim.txt"],
            dict(source="Native XSim, 29 coloured hardware posterior banks with no input crossbar, real check updates across all layers",
                 lanes=8,words=2,forced_passes=6,active_edges=masked_edges,lifted_checks=89088,groups=11136,
                 posterior_magnitude_limit=cap or None,compressed_address_lifetimes=compact,local_write_mapping=local,clamped_writes=clamps,
                 posterior_and_message_mismatches=0,terminal_outer_hard_bit_mismatches=0,channel_sha256=digest(folder/"channel.bin")))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--ooc",action="store_true")
    p.add_argument("--six-bit",action="store_true")
    p.add_argument("--compact",action="store_true")
    p.add_argument("--local",action="store_true")
    args=p.parse_args();run(args.ooc,args.six_bit,args.compact,args.local)

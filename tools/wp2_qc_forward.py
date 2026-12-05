"""Measure fixed QC lift routing, streaming posterior storage and persistent message SRAM together."""
import argparse
import random
import re
from common import DEFAULT_BIN,ROOT,run_tool,stage
from wp2_hardware import XDC,publish
from wp2_qc_lane import oracle,packed
from wp2_qc_tile import MAPPING

RTL=["rtl/qc_min_sum_lane.sv","rtl/qc_forward_tile.sv"]
GRAPH="results/wp2-qc-base.txt"


def geometry(layer):
    rows=[dict(tuple(map(int,v.split(":"))) for v in line.split())
          for line in (ROOT/GRAPH).read_text().splitlines() if line and not line.startswith("#")]
    offsets=[]
    for col,current in rows[layer].items():
        previous=next(rows[(layer-i)%29][col] for i in range(1,30) if col in rows[(layer-i)%29])
        offsets.append((current-previous)%256)
    degrees=[sum(col in row for row in rows) for col in rows[layer]]
    return offsets+[0]*(29-len(offsets)),degrees+[3]*(29-len(degrees))


def stimulus(work,offsets,degrees,lanes):
    rng=random.Random(0x51a9f)
    old={}
    pages=[None,None]
    with (work/"forward.txt").open("w",encoding="ascii",newline="\n") as stream:
        for epoch in range(65):
            page=epoch%2
            # p = q + old message. A variable of degree d has |q| <= 7*d
            # before adding the current edge's signed message.
            incoming_page=[[0]*256 for e in range(29)]
            for z in range(256):
                state=old.get((epoch%13,z//lanes,z%lanes),0)
                for e,d in enumerate(degrees):
                    magnitude=(state>>3)&7 if e==(state>>6)&31 else state&7
                    message=(-magnitude if state>>(11+e)&1 else magnitude) if e<28 or epoch%13%2 else 0
                    bound=7*d
                    q=rng.choice((-bound,bound)) if z%13==0 else rng.randint(-bound,bound)
                    incoming_page[e][(z+offsets[e])%256]=q+message
            pages[page]=incoming_page
            for group in range(256//lanes):
                current=pages[page]
                incoming=packed([current[e][lanes*group+z] for e in range(29) for z in range(lanes)],7)
                epoch_read=epoch-1
                context=epoch_read%13
                clean=epoch_read<13
                full=bool(context%2)
                post=state=0
                if epoch:
                    source=pages[1-page]
                    for z in range(lanes):
                        p=[source[e][(lanes*group+z+offsets[e])%256] for e in range(29)]
                        state_key=(context,group,z)
                        p,s=oracle(p,0 if clean else old[state_key],28+full)
                        old[state_key]=s
                        post|=packed(p,7)<<(203*z)
                        state|=s<<(40*z)
                stream.write(f"{int(epoch<64)} {page} {group} {incoming:x} {int(epoch>0)} {1-page} {group} "
                             f"{context} {int(clean)} {int(full)} {post:x} {state:x}\n")


def run(mode,post,messages,layer,narrow,carry,threshold,lanes=8,threads=2):
    variant=("-bounded" if narrow else "")+("-inferred" if not carry else "")+("-threshold" if threshold else "")
    if lanes!=8: variant+=f"-{lanes}lane"
    name=f"wp2-qc-forward-{layer}-{MAPPING[post]}-{MAPPING[messages]}{variant}-{mode}"
    tb="sim/tb_qc_forward_tile.sv";tcl="vivado/qc_forward.tcl"
    files=RTL+[GRAPH,"tools/wp2_qc_forward.py","tools/wp2_qc_tile.py","tools/wp2_qc_lane.py"]
    files+= [tb] if mode=="xsim" else [tcl,XDC]
    work=stage(name,files)
    offsets,degrees=geometry(layer)
    word=packed(offsets,8)
    pw=packed([(7*(d+1)).bit_length()+1 if narrow else 7 for d in degrees],3)
    cw=packed([(7*d).bit_length()+1 if narrow else 7 for d in degrees],3)
    if mode=="xsim":
        if (post,messages)!=(0,2): raise ValueError("Simulation uses fabric posterior and UltraRAM messages")
        constants=f"localparam [231:0] OFFSETS=232'h{word:058x};\nlocalparam [86:0] PW=87'h{pw:x},CW=87'h{cw:x};\nlocalparam CARRY={carry},THRESHOLD={int(threshold)},L={lanes},PACK={int(lanes!=8)};\n"
        (work/"forward-shifts.svh").write_text(constants,encoding="ascii")
        stimulus(work,offsets,degrees,lanes)
        run_tool(DEFAULT_BIN,"xvlog",["--sv",*RTL,tb],work,"compile.txt")
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","-L","unisims_ver","--timescale","1ns/1ps","tb_qc_forward_tile","-s","forward_tile"],work,"elab.txt")
        run_tool(DEFAULT_BIN,"xsim",["forward_tile","-R"],work,"sim.txt")
        if f"NEON_QC_FORWARD_PASS groups={16384//lanes} simultaneous={16128//lanes}" not in (work/"sim.txt").read_text(errors="replace"):
            raise ValueError((work/"sim.txt").read_text(errors="replace")[-1400:])
        data={"source":"Native XSim, actual relative QC lift rotations against independent direct-index updates",
              "checks":16384,"simultaneous_write_and_read_groups":16128//lanes,"max_consecutive_issued_groups":16384//lanes}
        logs=["forward-shifts.svh","forward.txt","sim.txt","compile.txt","elab.txt"]
    else:
        source=(work/RTL[1]).read_text()
        header=source[source.index("module neon_qc_forward_tile"):source.index(");")+2]
        header=header.replace("module neon_qc_forward_tile","module neon_qc_forward_fixed").replace("SHIFTS=0",f"SHIFTS=232'h{word:058x}")
        header=header.replace("POST_WIDTHS={29{3'd7}}",f"POST_WIDTHS=87'h{pw:x}").replace("CAVITY_WIDTHS={29{3'd7}}",f"CAVITY_WIDTHS=87'h{cw:x}")
        header=header.replace("EXPLICIT_CARRY=1",f"EXPLICIT_CARRY={carry}").replace("THRESHOLD_MIN=0",f"THRESHOLD_MIN={int(threshold)}")
        header=header.replace("LANES=8",f"LANES={lanes}").replace("PACK_POST=0",f"PACK_POST={int(lanes!=8)}")
        wrapper="rtl/qc_forward_fixed.sv"
        params=".LANES(LANES),.PACK_POST(PACK_POST),.POST_MEM(POST_MEM),.MSG_MEM(MSG_MEM),.EXPLICIT_CARRY(EXPLICIT_CARRY),.THRESHOLD_MIN(THRESHOLD_MIN),.SHIFTS(SHIFTS),.POST_WIDTHS(POST_WIDTHS),.CAVITY_WIDTHS(CAVITY_WIDTHS)"
        (work/wrapper).write_bytes((header+"\n    neon_qc_forward_tile #("+params+") unit(.*);\nendmodule\n").encode())
        run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",tcl,"-tclargs",str(post),str(messages),str(threads)],work,"native.txt")
        rpt=(work/"utilization.rpt").read_text(errors="replace")
        labels={"lut":"CLB LUTs","ff":"CLB Registers","dsp":"DSPs","bram36":"Block RAM Tile","uram":"URAM","lutram":"LUT as Distributed RAM"}
        data={"synthesis_threads":threads,"source":f"Vivado 2019.1 OOC synthesis, {lanes} simultaneous lifted checks, real fixed rotations, 64 retained message contexts"}
        for key,label in labels.items():
            match=re.search(r"^\|\s*"+label+r"\s*\*?\s*\|\s*([\d,.]+)",rpt,re.M)
            if not match: raise ValueError("Missing rotated tile utilization "+label)
            data[key]=float(match[1].replace(",","")) if key=="bram36" else int(match[1].replace(",",""))
        logs=[wrapper,"native.txt","hierarchy.rpt","utilization.rpt","unit.dcp"]
    data.update(layer=layer,relative_shifts=offsets,column_degrees=degrees,lossless_degree_widths=narrow,explicit_carry=bool(carry),threshold_min=threshold,posterior_storage=MAPPING[post],
                message_storage=MAPPING[messages],lanes=lanes,posterior_page_depth=256//lanes,
                packed_posterior_bits=bool(lanes!=8),excluded="global word scheduler, other layers, outer BCH, CRC and payload ports")
    publish(name,work,files,logs,data)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("xsim","synth"))
    p.add_argument("--post",choices=MAPPING,default="fabric");p.add_argument("--messages",choices=MAPPING[1:],default="ultra")
    p.add_argument("--threads",choices=(1,2),type=int,default=2)
    p.add_argument("--lanes",type=int,choices=(8,16,32),default=8)
    p.add_argument("--layer",type=int,choices=range(29),default=1)
    p.add_argument("--bounded",action="store_true");p.add_argument("--carry",choices=(0,1),type=int,default=1)
    p.add_argument("--threshold",action="store_true");a=p.parse_args()
    run(a.mode,MAPPING.index(a.post),MAPPING.index(a.messages),a.layer,a.bounded,a.carry,a.threshold,a.lanes,a.threads)

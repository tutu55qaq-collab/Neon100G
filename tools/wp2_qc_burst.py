"""Replay nine consecutive worst-iteration QC words through the real rate FIFO and application port."""
import argparse
import json
import re
from statistics import NormalDist
import subprocess
from common import DEFAULT_BIN,run_tool,stage
from wp2_hardware import TCL,XDC,publish
from wp2_payload import SIZE,route_payload
from wp2_qc_awgn import qc_model
from wp2_qc_receiver import K,LOGIC,TABLES


def run(mode,registered,banked=False,records=False,hard=False):
    name="wp2-qc-burst-"+("hard-cut-" if hard else "records-" if records else "banked-" if banked else "registered-" if registered else "")+mode
    logic=["rtl/llr_rate_fifo.sv",*LOGIC,"rtl/qc_burst_receiver.sv"]
    base=logic+TABLES+["results/wp2-qc-base.txt","tools/wp2_qc_tables.py"]
    if mode=="ooc":
        files=base+[TCL,XDC]
        route_payload(name,"neon_qc_burst_receiver",stage(name,files),files,["4"] if hard else ["3"] if records else ["2"] if banked else ["1"] if registered else [])
        return
    sources,model,env,exe=qc_model()
    tb="sim/tb_qc_burst.sv"
    files=base+sources+[tb,"tools/wp2_qc_burst.py"]
    work=stage(name,files)
    sigma=1/NormalDist().inv_cdf(1-.0168)
    noisy=[None]*9
    # A deterministic stress population, not used to estimate BER. Find a
    # received all-six-pass valid word at each *fixed* payload position.
    for attempt in range(32):
        seed=0x2bc141+attempt*7919
        for center in (1,4,7):
            if all(noisy[i] for i in range(center-1,center+2)): continue
            folder=model/f"{seed}-{center}";folder.mkdir()
            subprocess.run([str(exe),str(sigma),str(seed)],cwd=folder,
                           env=dict(env,NEON_CAPTURE_WORD_CENTER=str(center),NEON_CAPTURE_RECEIVED_RECORDS="1"),
                           stderr=subprocess.DEVNULL,check=True)
            tx=(folder/"tx-records.bin").read_bytes()
            for i in range(center-1,center+2):
                stem=folder/f"window-{i}"
                if noisy[i] or list(map(int,stem.with_suffix(".status").read_text().split()))!=[1,6]: continue
                bits=stem.with_suffix(".info").read_bytes()
                if len(bits)!=K or any(bit!=((tx[k//8]>>(7-k%8))&1) for k,bit in enumerate(bits,i*K)): continue
                noisy[i]=(seed,stem.with_suffix(".llr").read_bytes(),bits)
        if all(noisy): break
    if not all(noisy): raise ValueError("Missing consecutive independent six-iteration positives")
    app=b"".join(tx[f*SIZE+8:(f+1)*SIZE-4] for f in range(18))
    if len(app)!=18*3524: raise ValueError("Terminal reference shape")
    for key,seq,fmt in (("llr",(x&15 for _,raw,_ in noisy for x in raw),"x"),
                        ("info",(x for _,_,bits in noisy for x in bits),"x"),("app",app,"02x")):
        (work/f"burst-{key}.mem").write_bytes("".join(format(x,fmt)+"\n" for x in seq).encode("ascii"))
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*[f for f in logic if f.endswith(".sv")],tb],work,"compile.txt")
    bench="tb_qc_burst_hard_register" if hard else "tb_qc_burst_record_register" if records else "tb_qc_burst_banked" if banked else "tb_qc_burst_registered" if registered else "tb_qc_burst"
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","-L","unisims_ver","--timescale","1ns/1ps",bench,"-s","burst"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["burst","-R"],work,"sim.txt")
    log=(work/"sim.txt").read_text(errors="replace")
    row=re.search(r"NEON_QC_BURST_PASS (ticks=\d+ .*?catchup=\d+)",log)
    if not row: raise ValueError(log[-1500:])
    counters={key:int(v) for key,v in re.findall(r"(\w+)=(\d+)",row[1])}
    if counters["llrs"]!=9*65536 or counters["info"]!=9*K or counters["bytes"]!=18*3524:
        raise ValueError("Incomplete burst test")
    publish(name,work,files,["burst-llr.mem","burst-info.mem","burst-app.mem","compile.txt","elab.txt","sim.txt"],
            {"source":"Vivado 2019.1 full native XSim, real 100/112-DP ingress rate FIFO, six QC passes, 57 BCH constituents, CRC and actual application handshakes",
             "clock_mhz":312.5,"registered_check":registered or banked or records or hard,"elastic_bank_pipeline":banked or records or hard,"registered_records":records or hard,"registered_hard_bits":hard,"word_noise_seeds":[seed for seed,_,_ in noisy],"outer_geometry":[1023,824],
             "all_words_used_six_iterations":True,"native_counters":counters,"application_bit_mismatches":0,
             "application_gbps_at_nominal_clock":counters["bytes"]*8*.3125/counters["ticks"],
             "real_ingress_zero_backpressure":counters["input_stalls"]==0,"transmitted_payload_reference":"terminal scoreboard only"})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("xsim","ooc"))
    p.add_argument("--registered-check",action="store_true");p.add_argument("--banked",action="store_true")
    p.add_argument("--record-register",action="store_true")
    p.add_argument("--hard-register",action="store_true")
    a=p.parse_args();run(a.mode,a.registered_check,a.banked,a.record_register,a.hard_register)

"""Check the full-speed deinterleaved QC outer BCH, cross-word records, CRC and 512-bit app output."""
import argparse
import json
import re
import shutil
import subprocess
import zlib
from common import DEFAULT_BIN,ROOT,digest,run_tool,stage
from wp2_compare import build
from wp2_hardware import TCL,XDC,publish
from wp2_payload import BASE,PAYLOAD_RTL,SIZE,route_payload

RTL=["rtl/qc_outer_bch.sv","rtl/qc_outer_masks.svh","rtl/qc_outer_log.mem","rtl/qc_outer_roots.mem",
     "rtl/fec_paired_payload.sv","rtl/qc_parallel_payload.sv",*PAYLOAD_RTL]


def run(mode,local=False):
    name="wp2-qc-parallel-payload-"+("local-" if local else "")+mode
    if mode=="legacy":
        name="wp2-shared-fragment-regression"
        tb="sim/tb_fec_payload.sv";files=PAYLOAD_RTL+["rtl/fec_paired_payload.sv",tb,"tools/wp2_qc_parallel.py"]
        work=stage(name,files)
        original="wp2-paired-payload-xsim"
        reference=json.loads((ROOT/"results"/(original+".json")).read_bytes())
        stimulus=ROOT/"build"/original/"payload-input.txt"
        if digest(stimulus)!=reference["evidence_sha256"]["payload-input.txt"]: raise ValueError("Changed packer fixture")
        shutil.copyfile(stimulus,work/"payload-input.txt")
        run_tool(DEFAULT_BIN,"xvlog",["--sv",*[p for p in files if p.endswith(".sv")]],work,"compile.txt")
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","tb_fec_paired_payload","-s","shared"],work,"elab.txt")
        run_tool(DEFAULT_BIN,"xsim",["shared","-R"],work,"sim.txt")
        log=(work/"sim.txt").read_text(errors="replace")
        observed=[{k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",r)}
                  for r in re.findall(r"^NEON_PAYLOAD_CASE (.+)$",log,re.M)]
        if "NEON_PAYLOAD_PASS" not in log or observed!=reference["native_counters"]: raise ValueError(log[-1800:])
        publish(name,work,files,["compile.txt","elab.txt","sim.txt"],
                {"source":"Native XSim, rerun frozen payload-bank vectors after sharing the fragment assembler",
                 "reference_result":digest(ROOT/"results"/(original+".json")),"stimulus_sha256":digest(stimulus),
                 "native_counters":observed,"all_payload_and_timing_counters_equal":True})
        return
    if mode=="ooc":
        files=RTL+[TCL,XDC]
        route_payload(name,"neon_qc_parallel_payload",stage(name,files),files,["1"] if local else [])
        return
    driver="tools/wp2_qc_outer_frames.cpp"
    sources,model,env,exe=build([driver],driver=driver)
    tb="sim/tb_qc_parallel_payload.sv"
    files=RTL+sources+[tb,"tools/wp2_qc_parallel.py","tools/wp2_qc_tables.py"]
    work=stage(name,files)
    subprocess.run([str(exe)],cwd=model,env=env,check=True)
    tx=(model/"parallel-reference.bin").read_bytes()
    paths=[work/(s+".mem") for s in ("parallel-constituents","parallel-flags","parallel-app")]
    cases=[]
    with paths[0].open("w",encoding="ascii",newline="\n") as blocks, paths[1].open("w",encoding="ascii",newline="\n") as flags, paths[2].open("w",encoding="ascii",newline="\n") as apps:
        for scenario in range(2):
            prefix=f"parallel-{scenario}-"
            raw=(model/(prefix+"input.bin")).read_bytes()
            received=(model/(prefix+"records.bin")).read_bytes()
            ok=(model/(prefix+"words.bin")).read_bytes()
            if len(ok)!=255 or len(raw)!=255*57*128 or len(received)!=512*SIZE: raise ValueError("Incomplete outer reference")
            blocks.writelines(f"{int.from_bytes(raw[i:i+128],'little'):0256x}\n" for i in range(0,len(raw),128))
            accepted=wrong=damaged=missed=0
            payload=bytearray()
            for i in range(512):
                record=received[i*SIZE:(i+1)*SIZE];ref=tx[i*SIZE:(i+1)*SIZE]
                if zlib.crc32(ref[:-4])!=int.from_bytes(ref[-4:],"big"): raise ValueError("Bad TX reference")
                crc=zlib.crc32(record[:-4])==int.from_bytes(record[-4:],"big")
                seq=int.from_bytes(record[:8],"big")==BASE+i
                fec=all(ok[8*i*SIZE//56972:((i+1)*8*SIZE-1)//56972+1])
                verdict=(crc<<2)|(seq<<1)|fec
                flags.write(f"{verdict:x}\n")
                errors=sum((x^y).bit_count() for x,y in zip(record[8:-4],ref[8:-4]))
                wrong+=errors;damaged+=errors!=0;missed+=bool(errors) and crc
                if verdict==7:
                    if errors: raise ValueError("Unexpected CRC collision in directed controls")
                    accepted+=1;payload.extend(ref[8:-4])
            apps.writelines(f"{b:02x}\n" for b in payload.ljust(512*3524,b"\0"))
            cases.append({"expected_accepts":accepted,"uncorrectable_words":ok.count(0),"pre_crc_wrong_bits":wrong,
                          "damaged_frames":damaged,"crc_misses":missed})
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*[f for f in RTL if f.endswith(".sv")],tb],work,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","tb_qc_parallel_local" if local else "tb_qc_parallel_payload","-s","parallel_outer"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["parallel_outer","-R"],work,"sim.txt")
    log=(work/"sim.txt").read_text(errors="replace")
    rows=re.findall(r"NEON_QC_PARALLEL (case=\d+ .*?output_stalls=\d+)",log)
    if len(rows)!=2 or "NEON_QC_PARALLEL_PASS" not in log: raise ValueError(log[-1800:])
    for entry,row in zip(cases,rows):
        counts={k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",row)}
        if counts["accepted"]!=entry["expected_accepts"] or counts["frames"]!=512: raise ValueError("Unexpected native output count")
        entry["native_counters"]=counts;entry["nominal_application_gbps"]=counts["bytes"]*8*.3125/counts["ticks"]
    publish(name,work,files,[p.name for p in paths]+["compile.txt","elab.txt","sim.txt"],
            {"source":"Vivado 2019.1 native XSim from deinterleaved inner hard decisions through parallel 57-block outer BCH, CRC and actual bus handshakes",
             "includes_inner_qc_decode":False,"localized_short_syndrome":local,"clock_mhz":312.5,
             "applied_one_or_two_errors_to_each_positive_constituent":True,"cases":cases,"accepted_payload_bit_mismatches":0})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("xsim","ooc","legacy"))
    p.add_argument("--local-short",action="store_true")
    args=p.parse_args();run(args.mode,args.local_short)

"""Replay original LLRs around every naturally failed or wrongly decoded word in the varied holdout."""
import json
import re
import subprocess
import zlib
from common import ROOT, digest, stage
from wp2_compare import build
from wp2_hardware import publish
from wp2_payload import BASE, K, SIZE, PAYLOAD_RTL, RECEIVER_RTL, simulate_cases


def generate(sample, population, model, binary, env):
    seed=sample["noise_seed"]
    path=model/str(seed)
    path.mkdir()
    arguments=[str(binary),str(population["sigma"]),"release",str(seed),"span",str(sample["payload_seed"])]
    def capture(**options):
        subprocess.run(arguments,cwd=path,check=True,stderr=subprocess.DEVNULL,env=dict(env,**options))
        observed=json.loads((path/"product.json").read_bytes())
        if any(sample[k]!=v for k,v in observed.items() if k in sample):
            raise ValueError("Seed replay differs from the frozen population")
    capture(NEON_CAPTURE_RECEIVED_RECORDS="1",NEON_CAPTURE_FAILED_WORDS="1")
    centers=sorted(int(p.stem.split("-w")[1]) for p in path.glob("product-w*.llr"))
    if len(centers)!=sample["invalid_words"]+sample["undetected_wrong_words"]:
        raise ValueError("Missing affected codeword in replay")
    tx=(path/"tx-records.bin").read_bytes()
    rx=(path/"rx-records.bin").read_bytes()
    flags=(path/"frame-fec.bin").read_bytes()
    if len(tx)!=len(rx) or len(tx)!=512*SIZE or len(flags)!=512:
        raise ValueError("Incomplete received or transmitted records")
    for center in centers:
        capture(NEON_CAPTURE_WORD_CENTER=str(center))
        first=max(0,center-1)
        end=min(255,center+2)
        rows=[]
        statuses=[]
        for w in range(first,end):
            prefix=path/f"window-{w}"
            llr=prefix.with_suffix(".llr").read_bytes()
            info=prefix.with_suffix(".info").read_bytes()
            valid,iterations=map(int,prefix.with_suffix(".status").read_text().split())
            if len(llr)!=65536 or len(info)!=K or max(info)>1:
                raise ValueError("Incomplete codeword")
            statuses.append((valid,iterations))
            for i in range(256):
                soft="".join(format(v&15,"x") for v in reversed(llr[i*256:(i+1)*256]))
                bits=info[(i-16)*239:(i-15)*239] if 16<=i<255 else ()
                hard=sum(v<<(16+j) for j,v in enumerate(bits))
                rows.append((valid,soft,f"{hard:064x}"))
        frame_bits=SIZE*8
        first_frame=(first*K+frame_bits-1)//frame_bits
        end_frame=min(512,end*K//frame_bits)
        frames=[]
        events={}
        for i in range(first_frame,end_frame):
            got=rx[SIZE*i:SIZE*(i+1)]
            sent=tx[SIZE*i:SIZE*(i+1)]
            crc=zlib.crc32(got[:-4])==int.from_bytes(got[-4:],"big")
            seq=int.from_bytes(got[:8],"big")==BASE+i
            verdict=4*crc+2*seq+flags[i]
            errors=sum((a^b).bit_count() for a,b in zip(got[8:-4],sent[8:-4]))
            frames.append((verdict,got))
            events[(seed,i)]=(errors,int(verdict!=7),int(crc and errors>0),errors if verdict==7 else 0,int(errors>0))
        case=(first,first_frame*frame_bits-first*K,BASE+first_frame,rows,frames)
        window={"noise_seed":seed,"payload_seed":sample["payload_seed"],"affected_word":center,
                "first_word":first,"last_word":end-1,"first_frame":first_frame,"frames":len(frames)}
        yield case,statuses,events,window


def main():
    name="wp2-varied-windows-xsim"
    manifest=ROOT/"results/wp2-varied-awgn.json"
    population=json.loads(manifest.read_bytes())
    sources,model,env,binary=build()
    files=[*RECEIVER_RTL,*PAYLOAD_RTL,"rtl/fec_paired_payload.sv","rtl/fec_paired_receiver.sv",
           "sim/tb_fec_payload.sv","sim/tb_fec_varied_windows.sv","tools/wp2_payload.py","tools/wp2_varied_windows.py",*sources]
    work=stage(name,files)
    for f in sources:
        if not digest(work/f)==digest(model/f)==population["inputs_sha256"][f]:
            raise ValueError("Frozen reference model source differs")
    cases=[];windows=[];checks=[];unique={}
    for values in population["observations"]:
        sample=dict(zip(population["columns"],values))
        if sample["invalid_words"] or sample["undetected_wrong_words"]:
            for case,statuses,events,window in generate(sample,population,model,binary,env):
                checks.extend(f"{len(cases)} {ok} {it}\n" for ok,it in statuses)
                for key,event in events.items():
                    if key in unique and unique[key]!=event: raise ValueError("Overlapping windows disagree")
                    unique[key]=event
                cases.append(case)
                windows.append(window)
    if not cases: raise ValueError("No affected word in this population")
    fields=("known_application_errors","rejected_frames","crc_missed_corrupt_payload_frames",
            "delivered_application_errors","corrupt_payload_frames_before_crc")
    totals={key:sum(row[i] for row in unique.values()) for i,key in enumerate(fields)}
    if any(value!=population["totals"][key] for key,value in totals.items()):
        raise ValueError("Windows do not cover all affected frames")
    (work/"word-checks.txt").write_bytes("".join(checks).encode("ascii"))
    observed=simulate_cases(work,files,cases,"tb_fec_varied_windows")
    log=(work/"sim.txt").read_text(errors="replace")
    checked=re.findall(r"^NEON_VARIED_WORD group=\d+ cumulative=(\d+)",log,re.M)
    if list(map(int,checked))!=list(range(1,len(checks)+1)):
        raise ValueError("Incomplete native information-bit or iteration check")
    result={"source":"Vivado 2019.1 native XSim of the selected full LLR-to-application receiver on naturally affected AWGN windows",
            "population_sha256":digest(manifest),"windows":windows,"verified_word_visits":len(checks),
            "systematic_bits_compared":len(checks)*K,"original_coded_llrs":len(checks)*65536,
            "unique_complete_frames":len(unique),"unique_frame_counters":totals,"native_application_counters":observed}
    publish(name,work,files,["payload-input.txt","word-checks.txt","compile.txt","elab.txt","sim.txt"],result)


if __name__=="__main__":
    main()

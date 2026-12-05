"""Measure payload errors, rejected frames and undetected errors separately at the two AWGN endpoints."""
import argparse
import json
import math
import subprocess
from statistics import NormalDist
from common import ROOT, digest
from wp2_compare import build


def main(extended=False):
    sources,work,env,exe=build()
    records=[]
    targets=(.017,) if extended else (.016,.017)
    schedules=("flat",) if extended else ("flat","taper")
    for step in range(128 if extended else 16):
        for point,target in enumerate(targets):
            seed=(0xe15635 if extended else 0x791aed)+0x101*step+point*0x10000
            sigma=1/NormalDist().inv_cdf(1-target)
            for schedule in schedules:
                subprocess.run([str(exe),str(sigma),"release",str(seed),schedule],
                               env=env,cwd=work,check=True,stderr=subprocess.DEVNULL)
                row=json.loads((work/"product.json").read_text())
                records.append({"target":target,"seed":seed,"schedule":schedule,**row})
                print(target,seed,schedule,row["delivered_frames"],row["invalid_words"],row["known_application_errors"],flush=True)
            if not extended and any(records[-1][k]!=records[-2][k] for k in
                   ("hard_errors_before_quantization","hard_errors_after_quantization","zero_llrs")):
                raise ValueError("Mismatched paired channel inputs")
    totals=[]
    for target,schedule in ((t,s) for t in targets for s in schedules):
        group=[r for r in records if r["target"]==target and r["schedule"]==schedule]
        keys=("words","coded_bits","hard_errors_before_quantization","application_bits","known_application_errors",
              "frames","delivered_frames","crc_failed_frames","sequence_failed_frames","invalid_words",
              "undetected_wrong_words","delivered_application_errors","corrupt_payload_frames_before_crc",
              "crc_missed_corrupt_payload_frames","wrong_payload_bits_passing_crc_alone","frames_rejected_by_fec",
              "delivered_corrupt_frames")
        sums={k:sum(r[k] for r in group) for k in keys}
        sums["rejected_frames"]=sums["frames"]-sums["delivered_frames"]
        sums["realized_channel_ber"]=sums["hard_errors_before_quantization"]/sums["coded_bits"]
        sums["delivered_payload_bits"]=sums["delivered_frames"]*3524*8
        if sums["undetected_wrong_words"]==0:
            sums["zero_wrong_valid_words_95pct_upper_assuming_iid_words"]=-math.expm1(math.log(.05)/sums["words"])
        sums["payload_ber_before_rejection"]=sums["known_application_errors"]/sums["application_bits"]
        sums["frame_rejection_fraction"]=sums["rejected_frames"]/sums["frames"]
        sums["delivered_payload_ber"]=sums["delivered_application_errors"]/sums["delivered_payload_bits"]
        totals.append({"target":target,"schedule":schedule,**sums})
    out={"source":"C++ AWGN software, fixed payloads and independent noise seeds, eBCH and rectangle checks",
         "planned_seeds_per_point":128 if extended else 16,
         "totals":totals,"points":records,
         "inputs_sha256":{f:digest(work/f) for f in sources},"script_sha256":digest(ROOT/"tools/wp2_operating_ber.py")}
    filename="wp2-operating-ber-extended.json" if extended else "wp2-operating-ber.json"
    (ROOT/"results"/filename).write_bytes((json.dumps(out,indent=2)+"\n").encode())


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--extended",action="store_true",help="128 fresh seeds for the selected full search at 1.70 percent")
    main(p.parse_args().extended)

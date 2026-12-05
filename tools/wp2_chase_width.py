"""Measure the error-rate cost of reducing the candidate fanout of the full-rate Chase component."""
import json
from statistics import NormalDist
import subprocess
from common import ROOT, digest
from wp2_compare import build

def main():
    sources,work,env,exe=build()
    points=[]
    # Use two new noise seeds at the design/target operating points.
    for target,seed in ((0.0168,0xe62091),(0.0172,0x1acb02)):
        sigma=1/NormalDist().inv_cdf(1-target)
        records=[]
        for weak in (3,4,5,6):
            subprocess.run([str(exe),repr(sigma),"product",str(seed),str(weak)],env=env,cwd=work,check=True)
            raw=json.loads((work/"product.json").read_text())
            raw["weak_positions"]=weak
            raw["locator_queries_per_104_symbol_beat"]=13*(1<<weak)
            raw["realized_pre_fec_ber"]=raw["hard_errors_before_quantization"]/raw["coded_bits"]
            records.append(raw)
        if len({(r["hard_errors_before_quantization"],r["hard_errors_after_quantization"]) for r in records})!=1:
            raise ValueError("Fanouts were not tested on identical quantized words")
        points.append({"noise_seed":seed,"target_pre_fec_ber":target,"sigma":sigma,"fanouts":records})
    result={"source":"software, identical four-bit LLR for four fanouts at each of two new AWGN seeds",
            "points":points,"inputs_sha256":{f:digest(ROOT/f) for f in [*sources,"tools/wp2_compare.py","tools/wp2_chase_width.py"]}}
    (ROOT/"results/wp2-chase-width.json").write_bytes((json.dumps(result,indent=2)+"\n").encode())
    for point in points:
        print(point["target_pre_fec_ber"],[(r["weak_positions"],r["delivered_frames"],r["known_application_errors"]) for r in point["fanouts"]])

if __name__=="__main__":
    main()

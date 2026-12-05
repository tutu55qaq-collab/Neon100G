"""Exhaust all static nonnegative binary-point allocations of the 1/32 gain, without changing the output LSB."""
import itertools
import json
from common import ROOT,digest
from wp1_precision import corpus
from neon100g.mixed_fft import MixedFDE

def main():
    vectors,cases=corpus()
    rejected=[];passing=[]
    for bars in itertools.combinations(range(10),5):
        p=(-1,*bars,10)
        shifts=tuple(p[j+1]-p[j]-1 for j in range(6))
        model=MixedFDE(12,shifts)
        for n,(block,coeff,reference) in enumerate(cases):
            actual=model.apply(block,coeff)
            worst=max(max(abs(int((a-b).real)),abs(int((a-b).imag)))
                      for ap,bp in zip(actual,reference) for a,b in zip(ap,bp))
            if worst>2:
                rejected.append({"shifts":shifts,"first_failing_block":n,"component_error_lsb":worst})
                break
        else: passing.append(shifts)
    if len(rejected)+len(passing)!=252: raise AssertionError("Missing normalization schedule")
    out={"source":"software fixed-point sweep, same corpus and output LSB as independent direct convolution",
         "width":12,"architecture":"radix4x8/4x4 with saturating nearest-even narrowing at six boundaries",
         "schedules":252,"passing":passing,"failure_witnesses":rejected,
         "input_vector_sha256":vectors["vector_sha256"]["vectors.txt"],
         "inputs_sha256":{p:digest(ROOT/p) for p in ("tools/wp1_scale_search.py","neon100g/mixed_fft.py","tools/wp1_precision.py")}}
    (ROOT/"results/wp1-scale-search.json").write_bytes((json.dumps(out,indent=2)+"\n").encode())
    print("All 252 schedules assessed; passing:",passing)

if __name__=="__main__":
    main()

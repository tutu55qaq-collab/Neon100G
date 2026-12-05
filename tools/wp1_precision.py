"""Compare mixed-radix quantization to the independent causal FIR on the original signed ADC-count scale."""
import argparse
import json
import math
from pathlib import Path
import sys
from common import ROOT, digest
sys.path.insert(0,str(ROOT))
from neon100g.equalizer import direct, frequency, spectra
from neon100g.mixed_fft import MixedFDE
from sim.vectors import channels, generate

def corpus():
    work=ROOT/"build/wp1-vectors"
    work.mkdir(parents=True,exist_ok=True)
    vectors=generate(work)
    coeffs=[spectra(taps) for taps in channels()]
    cases=[]
    for line in (work/"vectors.txt").read_text().splitlines():
        reset,valid,index,word,*_=line.split()
        if reset=="1": past=[[0j]*16 for _ in range(2)]
        if valid!="1": continue
        value=int(word,16)
        def sample(k):
            v=(value>>(12*k))&4095
            return v-4096 if v>=2048 else v
        new=[[complex(sample(p*32+k),sample(p*32+16+k)) for k in range(16)] for p in range(2)]
        block=[a+b for a,b in zip(past,new)]
        n=int(index)
        cases.append((block,coeffs[n],direct(block,channels()[n],16)))
        past=new
    return vectors,cases

def measure(apply,cases):
    peak=signal=error=0
    for block,coeff,reference in cases:
        out=apply(block,coeff)
        for predicted,ideal in zip(out,reference):
            for x,y in zip(predicted,ideal):
                e=x-y
                peak=max(peak,abs(int(e.real)),abs(int(e.imag)))
                error+=int(e.real)**2+int(e.imag)**2
                signal+=int(y.real)**2+int(y.imag)**2
    return {"max_component_error_lsb":peak,"evm_percent":100*math.sqrt(error/signal),
            "sum_error_squared":error,"sum_reference_squared":signal}

def main():
    vectors,cases=corpus()
    old=measure(frequency,cases)
    configs=[(12,(1,1,1,1,0,1)),(12,(0,1,1,1,1,1)),(12,(1,0,2,1,0,1)),
             (13,(0,1,1,1,1,1)),(14,(0,0,1,1,1,2)),(15,(0,0,1,1,1,2)),
             (16,(0,0,0,1,2,2)),(17,(0,0,0,1,2,2))]
    trials=[]
    for width,shifts in configs:
        m=MixedFDE(width,shifts)
        result=measure(m.apply,cases)
        result.update(width=width,shifts=shifts,clipped_components=m.clipped,
                      evm_delta_percentage_points=result["evm_percent"]-old["evm_percent"])
        trials.append(result)
        print(width,shifts,result["max_component_error_lsb"],result["evm_percent"],m.clipped,flush=True)
    names=["neon100g/mixed_fft.py","neon100g/equalizer.py","sim/vectors.py","tools/wp1_precision.py"]
    record={"source":"software fixed-point comparison, original four cases and input amplitude, no channel noise",
            "new_dp_symbols":vectors["symbols_per_backend"],"data_vector_sha256":vectors["vector_sha256"]["vectors.txt"],
            "reference":"independent causal 16-tap 2x2 FIR, original 16-bit output LSB, no per-candidate gain fit",
            "baseline":old,"trials":trials,"inputs_sha256":{n:digest(ROOT/n) for n in names}}
    (ROOT/"results/wp1-precision.json").write_bytes((json.dumps(record,indent=2)+"\n").encode())

if __name__=="__main__":
    main()

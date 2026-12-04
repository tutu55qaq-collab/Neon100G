"""Make deterministic independent XSim stimuli and full-word expected outputs."""
import hashlib
import json
from pathlib import Path
from random import Random
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from neon100g.equalizer import direct, frequency, spectra

def packed(values, width):
    word = 0
    count = 0
    for count,value in enumerate(values,1):
        value = int(value)
        if not -(1<<(width-1)) <= value < 1<<(width-1):
            raise ValueError((value,width))
        word |= (value & ((1<<width)-1)) << ((count-1)*width)
    return f"{word:0{(count*width+3)//4}x}"

def components(pols, width):
    return packed((getattr(z,part) for pol in pols for part in ("real","imag") for z in pol), width)

def channels():
    cases = []
    for _ in range(4):
        cases.append([[0j]*16 for _ in range(4)])
    cases[0][0][0] = cases[0][3][0] = 1024
    cases[1][1][1] = 768j
    cases[1][2][6] = -896
    cases[1][0][0], cases[1][3][0] = 256-64j, 192j
    cases[2][0][0], cases[2][3][0] = 700, 800
    cases[2][1][15], cases[2][2][13] = 320-240j, -384j
    rng = Random(0xC0EF)
    for p,path in enumerate(cases[3]):
        path[0] = (600 if p in (0,3) else 160) + 80j
        for k in range(1,16):
            path[k] = complex(rng.randrange(-70,71),rng.randrange(-70,71))
    return cases

def generate(work):
    rng = Random(0x4E454F4E)
    cfg, records = [], []
    zero_data,zero_out = components([[0j]*16]*2,12), components([[0j]*8]*2,16)
    blocks = max_error = 0
    for case,taps in enumerate(channels()):
        bins=spectra(taps)
        cfg.append(" ".join(packed((getattr(z,part) for path in matrix for z in path),12)
                            for matrix in (bins,[path[:7] for path in taps]) for part in ("real","imag")))
        past = [[0j]*16 for _ in range(2)]
        records.append(f"1 0 {case} {zero_data} {zero_out} {zero_out}")
        for i in range(112):
            active = i < 80 or rng.random() >= 0.35
            if i < 3:
                # Straddle the window seam, exercise extrema, then settle to zero.
                new = [[0j]*16 for _ in range(2)]
                if i < 2:
                    new[0][15 if i==0 else 0] = -2048+2047j
                    new[1][14 if i==0 else 1] = 2047-2048j
            else:
                new = [[complex(rng.randrange(-900,901),rng.randrange(-900,901)) for _ in range(16)]
                       for _ in range(2)]
            if active:
                joined = [old+fresh for old,fresh in zip(past,new)]
                td = direct(joined,taps,7)
                fd = frequency(joined,bins)
                ideal = direct(joined,taps,16)
                for got,ref in zip(fd,ideal):
                    for x,y in zip(got,ref):
                        max_error=max(max_error,int(abs(x.real-y.real)),int(abs(x.imag-y.imag)))
                past = new
                blocks += 1
                expected_td, expected_fd = components(td,16), components(fd,16)
            else:
                expected_td = expected_fd = zero_out
            records.append(f"0 {int(active)} {case} {components(new,12)} {expected_td} {expected_fd}")
        records.extend([f"0 0 {case} {zero_data} {zero_out} {zero_out}"]*55)
    if max_error > 6:
        raise AssertionError(f"Fixed-point FDE diverged from causal FIR by {max_error} LSB")
    blobs = {"coefficients.txt":"\n".join(cfg)+"\n","vectors.txt":"\n".join(records)+"\n"}
    for name, data in blobs.items():
        (work/name).write_bytes(data.encode("ascii"))
    return {"channel_cases":len(cfg),"accepted_blocks":blocks,"symbols_per_backend":8*blocks,
            "longest_required_continuous_beats":80,"fde_vs_direct_max_component_lsb":max_error,
            "vector_sha256":{n:hashlib.sha256(s.encode("ascii")).hexdigest() for n,s in blobs.items()}}

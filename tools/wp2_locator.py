"""Generate compact GF tables and independently exhaust the complete 17-bit BCH syndrome space."""
import argparse
import json
import shutil
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage

TABLES=["rtl/bch256_log.mem","rtl/bch256_roots.mem"]
RTL="rtl/bch256_locator.sv"
TB="sim/tb_bch256_locator.sv"

def multiply(a,b):
    value=0
    while b:
        if b&1:
            value^=a
        a=(a<<1)^(0x11d if a&128 else 0)
        b>>=1
    return value

def write_mem(path,words,width):
    path.write_bytes("".join(f"{n:0{width}x}\n" for n in words).encode("ascii"))

def field():
    powers=[1]
    for _ in range(254):
        powers.append(multiply(powers[-1],2))
    if len(set(powers))!=255:
        raise ValueError("GF(256) generator has smaller order")
    return powers

def tables():
    powers=field()
    log={x:i for i,x in enumerate(powers)}
    values=[0]+[(3*log[x]%255)<<8|log[x] for x in range(1,256)]
    roots=[]
    for ratio in powers+[0]:
        pair=[z for z in range(1,256) if multiply(z,z)^z==1^ratio]
        roots.append((1<<16)|(log[pair[0]]<<8)|log[pair[1]] if len(pair)==2 else 0)
    return values,roots

def golden():
    # Enumerate physical error positions directly, independently of the normalized quadratic ROM.
    tags=[0x10000|(multiply(multiply(x,x),x)<<8)|x for x in field()]+[0x10000]
    result=[0]*131072
    result[0]=1<<16
    for i,tag in enumerate(tags):
        result[tag]=(2<<16)|(i<<8)
        for j in range(i):
            pair=tag^tags[j]
            if result[pair]:
                raise ValueError("Ambiguous weight-two syndrome")
            result[pair]=(3<<16)|(i<<8)|j
    return result

def simulate():
    files=[RTL,TB,*TABLES]
    work=stage("wp2-locator-xsim",files)
    for name,words,width in zip(TABLES,tables(),(4,5)):
        check=work/("calculated-"+name.split("/")[-1])
        write_mem(check,words,width)
        if check.read_bytes()!=(work/name).read_bytes():
            raise ValueError(f"Stale primitive ROM {name}")
    write_mem(work/"syndromes.mem",golden(),5)
    run_tool(DEFAULT_BIN,"xvlog",["--sv",RTL,TB],work,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","tb_bch256_locator","-s","locate"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["locate","-R"],work,"sim.txt")
    marker="NEON_BCH256_PASS checked=131072 invalid=98175 clean=1 single=256 pair=32640"
    if marker not in (work/"sim.txt").read_text(errors="replace"):
        raise ValueError((work/"sim.txt").read_text(errors="replace")[-1500:])
    dest=ROOT/"build/wp2-locator-xsim"
    dest.mkdir(parents=True,exist_ok=True)
    for name in ("compile.txt","elab.txt","sim.txt","syndromes.mem"):
        shutil.copyfile(work/name,dest/name)
    data={"source":"Vivado 2019.1 behavioral XSim, BCH syndrome-to-position pipeline",
          "primitive_polynomial":"0x11d","all_syndromes":131072,"uncorrectable_syndromes":98175,
          "clean":1,"single":256,"double":32640,"initiation_interval":1,"pipeline_cycles":4,
          "mismatches":0,"golden_vectors_sha256":digest(work/"syndromes.mem"),"native_log_sha256":digest(work/"sim.txt"),
          "inputs_sha256":{f:digest(ROOT/f) for f in [*files,"tools/wp2_locator.py"]}}
    (ROOT/"results/wp2-locator-xsim.json").write_bytes((json.dumps(data,indent=2)+"\n").encode())
    print(marker,flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("tables","xsim"))
    if p.parse_args().mode=="tables":
        for file,words,width in zip(TABLES,tables(),(4,5)):
            write_mem(ROOT/file,words,width)
    else:
        simulate()

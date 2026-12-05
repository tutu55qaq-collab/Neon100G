"""Exercise complete extended BCH words with exhaustive correctable patterns and higher-weight controls."""
from itertools import combinations
import json
import random
import shutil
from common import DEFAULT_BIN, ROOT, digest, run_tool, stage
from wp2_locator import RTL as LOCATOR, TABLES, field, golden, multiply

def make_vectors(out):
    tags=[(1<<16)|(multiply(multiply(x,x),x)<<8)|x for x in field()]+[1<<16]
    # Solve the systematic parity equations directly over GF(2).
    pivots={}
    for pos in [*range(16),255]:
        v,mask=tags[pos],1<<pos
        while v and v.bit_length() in pivots:
            tag,used=pivots[v.bit_length()]
            v^=tag; mask^=used
        if not v:
            raise ValueError("Parity columns linearly dependent")
        pivots[v.bit_length()]=(v,mask)
    def syndrome(word):
        v=0
        while word:
            low=word&-word
            v^=tags[low.bit_length()-1]; word^=low
        return v
    rng=random.Random(0x256239)
    words=[]
    for _ in range(32):
        w=rng.getrandbits(239)<<16
        s=syndrome(w)
        while s:
            tag,mask=pivots[s.bit_length()]; s^=tag; w^=mask
        assert syndrome(w)==0
        words.append(w)
    reference=golden()
    counts=[0]*5
    def line(index,positions):
        raw=words[index%len(words)]
        syn=0
        for pos in positions:
            raw^=1<<pos; syn^=tags[pos]
        code=reference[syn]; kind=code>>16; repaired=raw
        if kind>=2: repaired^=1<<((code>>8)&255)
        if kind==3: repaired^=1<<(code&255)
        counts[len(positions)]+=1
        if len(positions)<=2 and repaired!=words[index%len(words)]:
            raise ValueError("Independent component repair")
        out.write(f"{kind} {raw:064x} {repaired:064x}\n")
    i=0
    for weight in range(3):
        for positions in combinations(range(256),weight):
            line(i,positions); i+=1
    for weight in (3,4):
        for _ in range(512):
            line(i,rng.sample(range(256),weight)); i+=1
    return counts

def main():
    rtl="rtl/bch256_component.sv"; tb="sim/tb_bch256_component.sv"
    files=[rtl,LOCATOR,*TABLES,tb]
    work=stage("wp2-component-xsim",files)
    with (work/"components.txt").open("w",encoding="ascii",newline="\n") as out:
        counts=make_vectors(out)
    run_tool(DEFAULT_BIN,"xvlog",["--sv",rtl,LOCATOR,tb],work,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","tb_bch256_component","-s","component"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["component","-R"],work,"sim.txt")
    marker=f"NEON_BCH256_WORD_PASS words={sum(counts)}"
    if marker not in (work/"sim.txt").read_text(errors="replace"):
        raise ValueError((work/"sim.txt").read_text(errors="replace")[-1800:])
    dest=ROOT/"build/wp2-component-xsim"
    dest.mkdir(parents=True,exist_ok=True)
    for name in ("sim.txt","elab.txt","compile.txt","components.txt"):
        shutil.copyfile(work/name,dest/name)
    result={"source":"Vivado 2019.1 XSim, complete received word through parity, locator and bit correction",
            "error_weights_0_to_4":counts,"total_words":sum(counts),"application_words_in_rotation":32,
            "mismatches":0,"pipeline_cycles":7,"initiation_interval":1,
            "vector_sha256":digest(work/"components.txt"),"sim_log_sha256":digest(work/"sim.txt"),
            "inputs_sha256":{f:digest(ROOT/f) for f in [*files,"tools/wp2_component.py","tools/wp2_locator.py"]}}
    (ROOT/"results/wp2-component-xsim.json").write_bytes((json.dumps(result,indent=2)+"\n").encode())
    print(marker,flush=True)

if __name__=="__main__":
    main()

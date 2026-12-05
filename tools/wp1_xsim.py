"""Drive two precision candidates and the hard-DSP FIR from the original independent test corpus."""
import json
import shutil
from common import DEFAULT_BIN, MIXED_RTL, ROOT, digest, run_tool, stage
from wp1_precision import corpus
from neon100g.mixed_fft import MixedFDE
from sim.vectors import components

def main():
    files=MIXED_RTL+["sim/tb_mixed.sv"]
    work=stage("mixed-xsim",files)
    vectors,cases=corpus()
    source=ROOT/"build/wp1-vectors"
    shutil.copyfile(source/"coefficients.txt",work/"coefficients.txt")
    models=[MixedFDE(12,(1,1,1,1,0,1)),MixedFDE(14,(0,0,1,1,1,2))]
    maximum=[0,0]
    total_err=[0,0]
    energy=0
    with (work/"mixed_vectors.txt").open("w",encoding="ascii",newline="\n") as stream:
        n=0
        for line in (source/"vectors.txt").read_text().splitlines():
            reset,valid,idx,raw,td,_=line.split()
            outputs=["0","0"]
            if valid=="1":
                block,coeff,ref=cases[n]
                n+=1
                for pol in ref:
                    energy+=sum(int(y.real)**2+int(y.imag)**2 for y in pol)
                for j,model in enumerate(models):
                    mixed=model.apply(block,coeff)
                    outputs[j]=components(mixed,16)
                    for gp,rp in zip(mixed,ref):
                        for x,y in zip(gp,rp):
                            e=x-y
                            maximum[j]=max(maximum[j],abs(int(e.real)),abs(int(e.imag)))
                            total_err[j]+=int(e.real)**2+int(e.imag)**2
            stream.write(" ".join([reset,valid,idx,raw,td,*outputs])+"\n")
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*files,str(DEFAULT_BIN.parent/"data/verilog/src/glbl.v")],work,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","-L","unisims_ver","tb_mixed","glbl","-s","mixed"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["mixed","-R"],work,"sim.txt")
    log=(work/"sim.txt").read_text(errors="replace")
    if f"NEON_MIXED_PASS blocks={len(cases)}" not in log:
        raise ValueError(log[-3000:])
    evidence=ROOT/"build/wp1-xsim-local-c"
    evidence.mkdir(parents=True,exist_ok=True)
    for name in ("compile.txt","elab.txt","sim.txt","mixed_vectors.txt","coefficients.txt"):
        shutil.copyfile(work/name,evidence/name)
    models_files=["neon100g/mixed_fft.py","neon100g/equalizer.py","sim/vectors.py","tools/wp1_precision.py","tools/wp1_xsim.py"]
    out={"source":"Vivado 2019.1 XSim, UNISIM DSP48E2, full rate plus valid gaps",
         "input_vector_sha256":vectors["vector_sha256"]["vectors.txt"],"mixed_vector_sha256":digest(work/"mixed_vectors.txt"),
         "blocks_per_candidate":len(cases),"new_dp_symbols_per_candidate":8*len(cases),
         "latency_fde_td":[39,11],"rtl_mismatches":0,"fde_widths":[12,14],
         "direct_fir_peak_error_lsb":maximum,"direct_fir_evm_percent":[100*(e/energy)**0.5 for e in total_err],
         "inputs_sha256":{f:digest(ROOT/f) for f in files+models_files}}
    (ROOT/"results/wp1-xsim-local-c.json").write_bytes((json.dumps(out,indent=2)+"\n").encode())
    print(out,flush=True)

if __name__=="__main__":
    main()

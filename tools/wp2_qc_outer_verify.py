"""Independently enumerate every weight-zero, single and double error in the BCH mother word."""
from array import array
from common import DEFAULT_BIN,run_tool,stage
from wp2_hardware import publish


def main():
    name="wp2-qc-outer-exhaustive-xsim";rtl="rtl/qc_outer_bch.sv";tb="sim/tb_qc_outer_locator.sv"
    files=[rtl,tb,"rtl/qc_outer_log.mem","rtl/qc_outer_roots.mem","tools/wp2_qc_outer_verify.py"]
    work=stage(name,files)
    def multiply_x(x):
        return (x*2)^((1<<10)|9) if x&512 else x*2
    a=b=1;tags=[]
    for _ in range(1023):
        tags.append(a|(b<<10));a=multiply_x(a);b=multiply_x(multiply_x(multiply_x(b)))
    words=array("I",[0])*(1<<20)
    words[0]=1<<20
    for i,s in enumerate(tags):
        if words[s]: raise ValueError("Single syndrome collision")
        words[s]=(2<<20)|(i<<10)
        for j in range(i):
            pair=s^tags[j]
            if words[pair]: raise ValueError("Double syndrome collision")
            words[pair]=(3<<20)|(i<<10)|j
    with (work/"outer-oracle.mem").open("w",encoding="ascii",newline="\n") as f:
        f.writelines(f"{v:06x}\n" for v in words)
    run_tool(DEFAULT_BIN,"xvlog",["--sv",rtl,tb],work,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","tb_qc_outer_locator","-s","outer"],work,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["outer","-R"],work,"sim.txt")
    if "NEON_QC_OUTER_PASS syndromes=1048576 full_valid=523777 short_valid=339901" not in (work/"sim.txt").read_text(errors="replace"):
        raise ValueError((work/"sim.txt").read_text(errors="replace")[-1500:])
    publish(name,work,files,["outer-oracle.mem","sim.txt","compile.txt","elab.txt"],
            {"source":"Vivado 2019.1 XSim, all syndromes, independent enumeration of physical error coordinates",
             "syndromes_per_length":1<<20,"lengths":[1023,824],"bounded_decodable":[523777,339901],"mismatches":0})


if __name__=="__main__":
    main()

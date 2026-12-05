"""Check the four actual half-round RTL implementations against a separate software candidate enumeration."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
from common import DEFAULT_BIN,run_tool,stage
from wp2_hardware import publish
from wp2_top4_hw import RTL


def main(width):
    name=f"wp2-top4-{1<<width}-xsim"
    cpp="tools/wp2_top4_vectors.cpp";tb="sim/tb_top4_component.sv"
    files=[*RTL,tb,cpp,"neon100g/fec/bch.hpp","neon100g/fec/product.hpp","neon100g/fec/top4.hpp",
           "neon100g/fec/syndrome_span.hpp","tools/wp2_top4_xsim.py"]
    w=stage(name,files)
    compiler=os.environ.get("CXX") or shutil.which("g++") or "C:/Xilinx/Vivado/2019.1/tps/mingw/6.2.0/win64.o/nt/bin/g++.exe"
    env=dict(os.environ,PATH=str(Path(compiler).parent)+os.pathsep+os.environ["PATH"])
    exe=w/("vectors.exe" if os.name=="nt" else "vectors")
    subprocess.run([compiler,"-O3","-std=c++14",cpp,"-o",str(exe)],cwd=w,env=env,check=True)
    subprocess.run([str(exe),str(width)],cwd=w,env=env,check=True)
    run_tool(DEFAULT_BIN,"xvlog",["--sv",*[f for f in files if f.endswith(".sv")]],w,"compile.txt")
    run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps",f"tb_top4_{width}","-s","unit"],w,"elab.txt")
    run_tool(DEFAULT_BIN,"xsim",["unit","-R"],w,"sim.txt")
    expected=f"NEON_TOP4_PASS width={width} components=768 checked_hard_bits=196608 consecutive=53"
    if expected not in (w/"sim.txt").read_text(errors="replace"): raise ValueError("Incomplete XSim comparison")
    publish(name,w,files,["components.txt","compile.txt","elab.txt","sim.txt"],
            {"source":"Native Vivado 2019.1 XSim with independent software result at each valid output",
             "candidates":1<<width,"components":768,"checked_hard_bits":196608,"checked_extrinsic_llrs":196608 if width else 0,
             "checked_hard_validity":768 if not width else 0,"consecutive":53})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("width",type=int,choices=(0,4,5,6))
    main(p.parse_args().width)

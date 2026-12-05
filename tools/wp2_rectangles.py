"""Rebuild and verify the directed full-word rectangle experiment."""
import csv
import os
from pathlib import Path
import shutil
import subprocess
from common import ROOT,stage


def main():
    sources=["tools/wp2_rectangles.cpp","neon100g/fec/product.hpp","neon100g/fec/bch.hpp"]
    work=stage("wp2-rectangles",sources)
    compiler=os.environ.get("CXX") or shutil.which("g++") or "C:/Xilinx/Vivado/2019.1/tps/mingw/6.2.0/win64.o/nt/bin/g++.exe"
    env=dict(os.environ,PATH=str(Path(compiler).parent)+os.pathsep+os.environ["PATH"])
    exe=work/("rectangles.exe" if os.name=="nt" else "rectangles")
    subprocess.run([compiler,"-O3","-std=c++14",sources[0],"-o",str(exe)],cwd=work,env=env,check=True)
    data=subprocess.check_output([str(exe)],cwd=work,env=env).decode("ascii").splitlines()
    rows=list(csv.DictReader(data))
    if len(rows)!=54:
        raise ValueError("Incomplete rectangle populations")
    critical={(r["shape"],r["decoder"]):r for r in rows if r["origin"]=="0"}
    assert critical["4x4","1"]["final_rows"]=="19" and critical["4x4","1"]["final_cols"]=="0"
    assert critical["4x4","2"]["channel_fixed"]=="1" and critical["4x4","2"]["word_errors"]=="0"
    assert critical["3x5","2"]["valid"]=="0" and int(critical["3x5","2"]["word_errors"])>0
    (ROOT/"results/wp2-rectangles.csv").write_bytes(("\n".join(data)+"\n").encode("ascii"))


if __name__=="__main__":
    main()

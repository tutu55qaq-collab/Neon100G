"""Measure each real half-round's fully pipelined component, including sparse decoding and soft output."""
import argparse
import re
from common import DEFAULT_BIN,run_tool,stage
from wp2_hardware import XDC,publish
from wp2_pair import FILES

RTL=[*FILES,"rtl/bch256_math.svh","rtl/bch256_softvote.svh","rtl/spatial_chase.sv",
     "rtl/weak_tournament.sv","rtl/top4_component.sv","rtl/tpc_hard_component.sv"]


def main(width):
    name=f"wp2-top4-{1<<width}-synth"
    tcl="vivado/top4_cost.tcl"
    files=RTL+[XDC,tcl,"tools/wp2_top4_hw.py"]
    work=stage(name,files)
    run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",tcl,"-tclargs",str(width)],work,"native.txt")
    report=(work/"util.rpt").read_text(errors="replace")
    def value(label):
        hit=re.search(r"^\|\s*"+re.escape(label)+r"\s*\*?\s*\|\s*([\d,.]+)",report,re.M)
        if not hit: raise ValueError("Missing synthesis resource "+label)
        return float(hit[1].replace(",",""))
    result={"source":"Vivado 2019.1 native OOC synthesis, one complete component accepted per clock",
            "candidates":1<<width,"lut":int(value("CLB LUTs")),"ff":int(value("CLB Registers")),
            "dsp":int(value("DSPs")),"uram":int(value("URAM")),"bram36":value("Block RAM Tile")}
    publish(name,work,files,["native.txt","util.rpt","hierarchy.rpt","synth.dcp"],result)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("weak_bits",type=int,choices=(0,4,5,6))
    main(p.parse_args().weak_bits)

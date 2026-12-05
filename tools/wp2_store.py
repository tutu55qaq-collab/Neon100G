"""Exercise both orientations in native XSim and route the physical SLR3 bank array."""
import argparse
from common import DEFAULT_BIN, run_tool, stage
from ooc import read_metrics
from wp2_hardware import publish, TCL, XDC


def main(mode):
    rtl="rtl/soft_store.sv"
    tb="sim/tb_soft_store.sv"
    sim=mode=="xsim"
    files=[rtl,tb] if sim else [rtl,TCL,XDC]
    name="wp2-store-registered-"+mode
    work=stage(name,files)
    data={"source":"Vivado 2019.1 " + ("behavioral XSim" if sim else "SLR3 OOC placement and routing"),
          "complete_row_components_per_tick":9,"additional_components_per_two_ticks":8,
          "packed_bits_per_direction_per_tick":26624,"local_word_contexts":[2,2]}
    if sim:
        run_tool(DEFAULT_BIN,"xvlog",["--sv",rtl,tb],work,"compile.txt")
        run_tool(DEFAULT_BIN,"xelab",["--mt","2","--timescale","1ns/1ps","tb_soft_store","-s","store"],work,"elab.txt")
        run_tool(DEFAULT_BIN,"xsim",["store","-R"],work,"sim.txt")
        marker="NEON_SOFT_STORE_PASS reads=2048 concurrent=1792 bits_per_direction=26624"
        if marker not in (work/"sim.txt").read_text(errors="replace"):
            raise ValueError((work/"sim.txt").read_text(errors="replace")[-1500:])
        data.update(checked_read_beats=2048,overlapping_read_write_beats=1792,byte_mismatches=0,
                    full_group_turn_cycles=256,folded_group_turn_cycles=512)
        logs=["compile.txt","elab.txt","sim.txt"]
    else:
        run_tool(DEFAULT_BIN,"vivado",["-mode","batch","-nolog","-nojournal","-source",TCL,"-tclargs","neon_soft_store"],work,"native.txt")
        metrics=read_metrics(work)
        data.update(metrics=metrics,register_paths=dict(line.split(" ",1) for line in (work/"internal-paths.txt").read_text().splitlines()))
        logs=["native.txt","timing.rpt","utilization.rpt","route.rpt","drc.rpt","internal-paths.txt","unit.dcp"]
    publish(name,work,files,logs,data)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=["xsim","ooc"])
    main(p.parse_args().mode)

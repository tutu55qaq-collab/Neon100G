"""Measure signed updates using spare, feed-forward XOR taps of the same carry chain."""
import argparse
import re
from common import DEFAULT_BIN,run_synthesis,run_tool,stage
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization


def main(mode):
    rtl='rtl/qc267_tapped_add.sv';reference='rtl/qc_min_sum_lane.sv'
    bench='sim/tb_qc267_tapped_add.sv';tcl='vivado/qc267_tapped_add.tcl'
    files=[rtl,reference,'tools/wp2_qc267_tapped_add.py',bench,tcl,'vivado/internal-clock.xdc']
    name='wp2-qc267-tapped-add-'+mode;work=stage(name,files)
    if mode=='xsim':
        run_tool(DEFAULT_BIN,'xvlog',['--sv',rtl,bench],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps','tb_qc267_tapped_add','-s','tapped'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['tapped','-R'],work,'sim.txt')
        if 'QC267_TAPPED_PASS combinations=65536 signed_updates=131072' not in (work/'sim.txt').read_text():
            raise ValueError((work/'sim.txt').read_text()[-600:])
        result=dict(source='Native XSim against signed arithmetic for every posterior, magnitude pair, sign, selector and enable',
                    widths=[6,7],signed_updates=131072,mismatches=0)
        logs=['compile.txt','elab.txt','sim.txt']
    else:
        generated='rtl/qc267_adders.sv'
        lines=[]
        for variant in ('original','tapped'):
            unit='neon_qc_selected_add' if variant=='original' else 'neon_qc267_tapped_add'
            lines.append(f'''module neon_qc267_adders_{variant}(input wire clk,input wire [27:0] values,
                input wire [5:0] m,input wire [11:0] control,output reg [27:0] result);
                reg [27:0] v;reg [5:0] mag;reg [11:0] c;always @(posedge clk) begin v<=values;mag<=m;c<=control;end
                for(genvar j=0;j<4;j=j+1) begin
                    localparam W=6+j%2;wire [W-1:0] sum;
                    {unit} #(.W(W)) arithmetic(v[7*j+:W],mag[2:0],mag[5:3],c[3*j],c[3*j+1],c[3*j+2],sum);
                    always @(posedge clk) result[7*j+:7]<={{{{(7-W){{sum[W-1]}}}},sum}};
                end
            endmodule''')
        (work/generated).write_text('\n'.join(lines)+'\n');files.append(generated);logs=['native.txt']
        retries=run_synthesis(work,tcl,[]);logs+=retries
        physical={}
        for variant in ('original','tapped'):
            reports=[variant+s for s in ('.rpt','-route.rpt','-drc.rpt','-internal.txt')]
            logs+=reports;drc=(work/reports[2]).read_text(errors='replace')
            loops=bool(re.search(r'LUTLP-1|TIMING-23',drc))
            margins={k:float(v) for k,v in (s.split() for s in (work/reports[3]).read_text().splitlines())}
            physical[variant]=dict(resources=utilization(work/reports[0]),internal_ns=margins,loop_reported=loops)
        result=dict(source='Native SLR3 place and route of four independent registered signed updates with a common minimum pair',
                    physical=physical)
    publish(name,work,files,logs,result)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('mode',choices=('xsim','ooc'))
    main(parser.parse_args().mode)

"""Measure a complete 29-input minimum tree at the production pipeline boundaries."""
import argparse
import re
from common import DEFAULT_BIN,run_tool,run_synthesis,stage
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization


def main(mode):
    rtl='rtl/qc_min_sum_lane.sv';mapped='rtl/qc267_min_merge.sv';tcl='vivado/qc267_rank.tcl'
    files=[rtl,mapped,tcl,'vivado/internal-clock.xdc','sim/tb_qc267_rank.sv','tools/wp2_qc267_rank.py']
    name='wp2-qc267-rank-'+mode;work=stage(name,files)
    original=(work/rtl).read_text()
    begin=original.index('    if(!THRESHOLD_MIN) for')
    end=original.index(' else begin : threshold_minima',begin)
    tree=original[begin:end].replace('if(!THRESHOLD_MIN) for','for',1)
    start=tree.index('            wire left=')
    stop=tree.index('            if(level%2',start)
    compact=tree[:start]+'''            wire [10:0] combined;
            neon_qc267_min_merge #(.LEAF(level==0)) merge_node(a,b,combined);
'''+tree[stop:]
    generated='rtl/qc267_rank_trees.sv'
    top=[]
    for label,logic in [('original',tree),('compact',compact)]:
        top+=['module neon_qc267_rank_'+label+'(input wire clk,input wire [86:0] data,output wire [10:0] result);',
              '    wire [10:0] tree[1:63];',
              "    for(genvar e=0;e<29;e=e+1) assign tree[32+e]={data[3*e+:3],3'd7,e[4:0]};",
              "    for(genvar e=29;e<32;e=e+1) assign tree[32+e]={3'd7,3'd7,e[4:0]};",
              logic,'    assign result=tree[1];','endmodule']
    (work/generated).write_text('\n'.join(top)+'\n')
    if mode=='synth':
        retry=run_synthesis(work,tcl,[])
        names=['original','compact']
        area={n:utilization(work/(n+'.rpt')) for n in names}
        publish(name,work,[*files,generated],['native.txt',*[n+'.rpt' for n in names],*retry],
                dict(source='Vivado 2019.1 OOC synthesis of two complete registered 29-input minima/index trees',
                     resources=area,lut_difference=area['compact']['lut']-area['original']['lut']))
    else:
        bench='sim/tb_qc267_rank.sv'
        run_tool(DEFAULT_BIN,'xvlog',['--sv',mapped,generated,bench],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps',
                 'tb_qc267_rank','-s','rank'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['rank','-R'],work,'sim.txt')
        proof=re.search(r'QC267_RANK_PASS nodes=(\d+) vectors=(\d+)',(work/'sim.txt').read_text())
        if not proof: raise RuntimeError((work/'sim.txt').read_text()[-1200:])
        publish(name,work,[*files,generated],['compile.txt','elab.txt','sim.txt'],
                dict(source='Native XSim against independent ordered minima and production pipeline',
                     merge_inputs_checked=int(proof[1]),rank_vectors_checked=int(proof[2]),mismatches=0))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=('xsim','synth'))
    main(p.parse_args().mode)

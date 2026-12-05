"""Link smaller native syntheses of the same 1,305-bank RTL and frozen scheduling ROM."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import shutil

from common import ROOT,digest,stage,run_synthesis
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization


def main(snapshot):
    prior='wp2-qc-segmented-ports-xsim'
    receipt=json.loads((ROOT/'results'/(prior+'.json')).read_bytes())
    native=ROOT/'build'/prior
    rtl='rtl/qc_phase_fabric.sv'
    rom='rtl/phase_transport.mem'
    geometry='rtl/qc_phase_config.svh'
    for name,sha in ((rom,receipt['evidence_sha256'][rom]),(geometry,receipt['evidence_sha256'][geometry]),(rtl,receipt['inputs_sha256'][rtl])):
        if digest(native/name)!=sha: raise ValueError('Changed simulated bank RTL or schedule')
    tcl='vivado/qc_phase_partitions.tcl';name='wp2-qc-segmented-ports-partitioned-synth'
    files=[rtl,tcl,'vivado/internal-clock.xdc','tools/wp2_qc_phase_partitions.py','results/'+prior+'.json']
    work=stage(name,files);shutil.copyfile(native/rtl,work/rtl);shutil.copyfile(native/rom,work/rom);files.append(rom)
    code=(work/rtl).read_text();schedule=(work/rom).read_text().splitlines()
    counts=int(re.search(r'QC_PHASE_ULTRAS (\d+)',(native/geometry).read_text())[1])
    ports=len(schedule)//32
    if ports!=1305 or counts!=264: raise ValueError('Expected all 264 ultra and 1041 half-block ports')
    part_size=64
    top=[];instances=[];offset=0
    for i,lo in enumerate(range(0,ports,part_size)):
        n=min(part_size,ports-lo);ultras=max(0,min(n,counts-lo))
        width=72*ultras+36*(n-ultras)
        module=f'neon_phase_segment_{i}'
        table=f'rtl/segment{i}.mem';unit=f'rtl/segment{i}.sv'
        text=code.replace('`include "rtl/qc_phase_config.svh"','').replace('module neon_qc_phase_fabric(',f'module {module}(')
        text=text.replace('`QC_PHASE_WIDTH',str(width)).replace('`QC_PHASE_ULTRAS',str(ultras)).replace('`QC_PHASE_PORTS',str(n)).replace(rom,table)
        (work/unit).write_bytes(text.encode());(work/table).write_bytes(('\n'.join(schedule[32*lo:32*(lo+n)])+'\n').encode())
        top.append('(* black_box *) '+text[text.index('module '):text.index(');')+2]+'\nendmodule')
        instances.append(f'    {module} block{i}(clk,phase,visit_number,write_values[{offset}+:{width}],read_values[{offset}+:{width}]);')
        offset+=width;files += [table,unit]
    top += [f'module neon_phase_combined(input wire clk,input wire [4:0] phase,input wire [3:0] visit_number,input wire [{offset-1}:0] write_values,output wire [{offset-1}:0] read_values);',*instances,'endmodule']
    shell='rtl/phase_shell.sv';(work/shell).write_bytes(('\n'.join(top)+'\n').encode());files.append(shell)
    if snapshot:
        cache=Path(snapshot)
        for f in files:
            if digest(work/f)!=digest(cache/f): raise ValueError('Checkpoint sources differ')
        for i in range(len(instances)):
            dcp=f'segment{i}.dcp';report=f'segment{i}.rpt'
            if (cache/dcp).is_file() and (cache/report).is_file():
                shutil.copyfile(cache/dcp,work/dcp);shutil.copyfile(cache/report,work/report)
    retries=run_synthesis(work,tcl,[str(len(instances))])
    reports=[f'segment{i}.rpt' for i in range(len(instances))]
    publish(name,work,files,reports+['native.txt','linked.rpt','utilization.rpt','hierarchy.rpt','storage.dcp']+retries,
        dict(source='Vivado 2019.1 native linked and optimized netlist for all 1305 frozen physical state ports',
             partitions=len(instances),physical_banks=ports,shared_data_width=offset,zero_unresolved_black_boxes=True,
             metrics=utilization(work/'utilization.rpt'),inherited_native_xsim=prior,post_route_timing_measured=False,
             excludes='compute, pin selectors, channel input, final hard decisions, BCH/CRC and business output'))


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__);parser.add_argument('--snapshot')
    main(parser.parse_args().snapshot)

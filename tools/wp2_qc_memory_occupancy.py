"""Place both full-sized storage partitions of the frozen ahead-prefetch image in SLR3."""
from argparse import ArgumentParser
import json
from pathlib import Path
import re
import shutil

from common import ROOT,digest,run_synthesis,stage
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization


def main(parent):
    parent=Path(parent)
    old='wp2-qc-link29-posterior-compact-sixbit-messages-plus16-synth'
    folder=ROOT/'build'/old
    receipt=json.loads((ROOT/'results'/(old+'.json')).read_bytes())
    graph=json.loads((ROOT/'results/wp2-qc-link-banks.json').read_bytes())
    layout=(parent/'rtl/qc_link_layout.svh').read_text()
    slots=dict((int(k),int(v)) for k,v in re.findall(r'(\d+): qc_link_slots=(\d+);',layout))
    if [slots[i] for i in range(29)]!=graph['posterior_slots_per_bank'] or receipt['widths']!=[6]*29:
        raise ValueError('The historical RAM macros do not match this receiver geometry')
    for key,filename in [('rtl/qc_wide_post.sv','rtl/qc_wide_post.sv'),('storage.dcp','storage.dcp')]:
        expected=(receipt['inputs_sha256'] if key.startswith('rtl/') else receipt['evidence_sha256'])[key]
        if digest((parent if key.startswith('rtl/') else folder)/filename)!=expected: raise ValueError('Changed RAM macro or DCP')
    native=(parent/'native.txt').read_text(errors='replace')
    if 'EARLY_ISSUE=1' not in native or not (parent/'channel-cut-clear.flag').is_file():
        raise ValueError('First-use checkpoint must be the completed ahead-prefetch partition')
    narrow,wide=receipt['helper_contexts'],receipt['wide_contexts']
    if (narrow,wide,receipt['helper_lanes'])!=(4,16,16) or not receipt['check_message_arrays_included']:
        raise ValueError('Wrong number of real memory instances')
    tcl='vivado/qc_memory_occupancy.tcl'
    files=['vivado/internal-clock.xdc',tcl,'tools/wp2_qc_memory_occupancy.py','results/'+old+'.json','results/wp2-qc-link-banks.json']
    name='wp2-qc-ahead-memory-occupancy-ooc'
    work=stage(name,files)
    (work/'rtl').mkdir()
    for f in ('qc_link_layout.svh','qc_link_update.sv','qc_matrix_engine.sv','qc_full_receiver.sv','qc_wide_post.sv','qc_channel_prefetch.sv','qc_prefetch_map.svh'):
        shutil.copyfile(parent/'rtl'/f,work/'rtl'/f);files.append('rtl/'+f)
    shutil.copyfile(parent/'channel-cut.dcp',work/'channel.dcp');shutil.copyfile(folder/'storage.dcp',work/'posterior.dcp')
    channel=(parent/'rtl/qc_channel_prefetch.sv').read_text()
    storage=(folder/'rtl/storage_cut.sv').read_text()
    def stub(source,module):
        start=source.index('module '+module+'(') if 'module '+module+'(' in source else source.index('module '+module+' #(')
        return '(* black_box *) '+source[start:source.index(');',start)+2]+'\nendmodule\n'
    # Independent primary IO keeps every bit of both real macros observable.
    wrapper=stub(storage,'neon_qc_storage_cut')+stub(channel,'neon_qc_channel_prefetch')+"""
module neon_qc_memory_occupancy(input wire clk,rst,input wire [88:0] we,re,input wire [10:0] wa,ra,
    input wire [10239:0] wd,output wire [88:0] read_parity,input wire load,input wire [3:0] load_ctx,
    input wire [6:0] pair_index,input wire [2047:0] channel_pair,output wire loaded,output wire [3:0] loaded_ctx,
    input wire request,input wire [3:0] request_ctx,input wire [4:0] request_layer,
    output wire request_ready,valid,output wire [3:0] current_ctx,output wire [4:0] current_layer,
    input wire consume,output wire [29695:0] operands,output wire available);
    neon_qc_storage_cut posterior(clk,we,re,wa,ra,wd,read_parity);
    neon_qc_channel_prefetch channel(clk,rst,load,load_ctx,pair_index,channel_pair,loaded,loaded_ctx,
        request,request_ctx,request_layer,request_ready,valid,current_ctx,current_layer,consume,operands,available);
endmodule
"""
    generated='rtl/occupancy.sv';(work/generated).write_bytes(wrapper.encode())
    error=None;retries=[]
    try: retries=run_synthesis(work,tcl,[])
    except RuntimeError as exc: error=str(exc)
    logs=[f for f in ['native.txt','memory.dcp','optimized-utilization.rpt','hierarchy.rpt','demand.rpt','placed-utilization.rpt'] if (work/f).exists()]
    if 'optimized-utilization.rpt' not in logs: raise RuntimeError(error or 'No complete linked resource counts')
    report=(work/'native.txt').read_text(errors='replace')
    failure=re.search(r'ERROR: \[Place 30-640\][^\n]*',report)
    if error and not failure: raise RuntimeError(error)
    publish(name,work,files+[generated],logs+retries,dict(source='Vivado 2019.1 physical capacity check of main/helper posterior and check memories together with all 16 main first-use contexts',
        complete_receiver=False,all_cut_black_boxes_resolved=True,main_contexts=wide,helper_contexts=narrow,physical_region='SLR3',
        linked_optimized=utilization(work/'optimized-utilization.rpt'),placement_failure=failure.group() if failure else None,
        placed='placed-utilization.rpt' in logs,channel_dcp_sha256=digest(work/'channel.dcp'),
        posterior_dcp_sha256=digest(work/'posterior.dcp'),excludes='arithmetic, additional input and hard-decision storage, BCH/CRC and business output'))


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('parent',help='frozen full OOC directory containing the optimized ahead-prefetch checkpoint')
    main(cli.parse_args().parent)

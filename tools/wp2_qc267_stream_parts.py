"""Bound native synthesis of a complete streaming terminal by its physical column groups."""
import json
import re
import shutil
from pathlib import Path
from zipfile import ZipFile

from common import ROOT,digest,run_synthesis
from wp2_qc267_bch_banks import FILE
from wp2_qc267_stream_checks import DELAY,GENERATED


SCRIPT='vivado/qc267_stream_terminal_parts.tcl'
TOP='neon_qc267_final_signs'


def header(source,module):
    start=source.index('module '+module+'(')
    return source[start:source.index(');',start)+2]


def partition(work):
    original=(work/FILE).read_text()
    prefix,columns=original.split('    if(1) begin : column_0\n',1)
    marker='    wire [7:0] offset;'
    columns,rotation=columns.split(marker,1)
    by_column=re.split(r'    if\(1\) begin : column_(\d+)\n',columns)
    items=[by_column[0]]
    for n in range(1,len(by_column),2):
        if int(by_column[n])!=len(items): raise ValueError('Column group order changed')
        items.append(by_column[n+1])
    if len(items)!=227: raise ValueError('Missing information column')
    parts=[];stubs=[];files=[];parent=[prefix];sample=0
    for base in range(0,227,16):
        count=min(16,227-base);name=f'neon_qc267_bch_columns_{base}'
        body=['    if(1) begin : column_'+str(c)+'\n'+items[c] for c in range(base,base+count)]
        pins=sorted({int(p) for p in re.findall(r'signs\[(\d+)\+:3\]',''.join(body))})
        pin_index={p:3*n for n,p in enumerate(pins)}
        ports=(f'module {name}(input wire clk,input wire [6:0] phase,input wire [3:0] visit_index,'
               f'input wire [5:0] read_group,input wire read_epoch,input wire [{3*len(pins)-1}:0] pins,'
               f'output wire [{24*count-1}:0] bits);')
        child=[ports]
        for c,block in enumerate(body,base):
            block=re.sub(r'signs\[(\d+)\+:3\]',lambda m:f'pins[{pin_index[int(m[1])]}+:3]',block)
            write_output=rf'stage\[0\]\[{c}\]\[(\d+)\+:3\]'
            block,n=re.subn(write_output,lambda m:f'bits[{24*(c-base)+int(m[1])}+:3]',block)
            if n!=8 or 'stage[' in block or 'signs[' in block: raise ValueError('Incomplete physical column boundary')
            child.append(block)
        path=f'rtl/{name}.sv';(work/path).write_text('\n'.join(child)+'\nendmodule\n')
        files.append(path);parts.append(name);stubs.append('(* black_box *) '+ports+'\nendmodule')
        sample+=len(pins)
        inputs='{'+','.join(f'signs[{p}+:3]' for p in reversed(pins))+'}'
        parent.append(f'    wire [{24*count-1}:0] group{base};')
        parent.append(f'    {name} part{base}(clk,phase,visit_index,read_group,read_epoch,{inputs},group{base});')
        for k in range(count): parent.append(f'    assign stage[0][{base+k}]=group{base}[{24*k}+:24];')
    shell='rtl/qc267_bch_shell.sv';shell_stubs='rtl/qc267_bch_column_stubs.sv'
    (work/shell).write_text('\n'.join(parent)+'\n'+marker+rotation)
    (work/shell_stubs).write_text('\n'.join(stubs)+'\n')
    final_stubs='rtl/qc267_stream_stubs.sv'
    leaves=[(GENERATED,'neon_qc267_stream_checks'),(FILE,'neon_qc267_bch_banks')]
    (work/final_stubs).write_text('\n'.join('(* black_box *) '+header((work/f).read_text(),n)+'\nendmodule' for f,n in leaves)+'\n')
    (work/'bch-parts.txt').write_text('\n'.join(parts)+'\n')
    return [*files,shell],dict(groups=len(parts),information_columns=227,physical_output_bits=24*227,
                               distinct_input_triplets_by_group=sample)


def synthesize(work):
    if (work/(TOP+'.dcp')).exists(): return
    generated,mapping=partition(work)
    record=ROOT/'results/wp2-qc267-stream-checks-synth.json'
    if record.is_file():
        prior=json.loads(record.read_bytes());source=ROOT/'build'/record.stem
        paths=[GENERATED,DELAY,'vivado/internal-clock.xdc']
        if all(prior['inputs_sha256'].get(p)==digest(work/p)==digest(source/p) for p in paths):
            if digest(source/'stream.dcp')!=prior['evidence_sha256']['stream.dcp']:
                raise ValueError('Changed physical streaming parity partition')
            with ZipFile(source/'stream.dcp') as z:
                if z.testzip() is not None: raise ValueError('Unreadable parity DCP')
            shutil.copyfile(source/'stream.dcp',work/'neon_qc267_stream_checks.dcp')
            shutil.copyfile(source/'utilization.rpt',work/'neon_qc267_stream_checks.rpt')
            mapping['reused_parity_sha256']=digest(source/'stream.dcp')
    run_synthesis(work,SCRIPT,[])
    shutil.copyfile(work/'native.txt',work/'native-stream-terminal.txt')
    inputs=[*generated,'rtl/qc267_bch_column_stubs.sv','rtl/qc267_stream_stubs.sv','bch-parts.txt',SCRIPT]
    mapping['partition_sources_sha256']={f:digest(work/f) for f in inputs}
    mapping['checkpoint_sha256']=digest(work/(TOP+'.dcp'))
    (work/'stream-terminal-parts.json').write_text(json.dumps(mapping,indent=2)+'\n')

"""Lower the frozen terminal into bounded native synthesis partitions."""
import argparse
import json
from pathlib import Path
import re
import shutil
from common import ROOT,digest,run_synthesis,stage
from wp2_hardware import publish


ORIGINAL=['rtl/qc267_final_signs.sv','rtl/qc267_control.sv','rtl/qc267_sign_column.sv',
          'rtl/qc267_syndrome.sv','rtl/qc_matrix_geometry.svh','rtl/qc_outer_probe.sv',
          'rtl/qc_outer_masks.svh','rtl/qc267_verdict.sv']
TCL='vivado/qc267_terminal_parts.tcl'


def lower(work):
    original=(work/ORIGINAL[0]).read_text()
    split=original.index('    wire [767:0] column0;')
    end=original.index('    neon_qc267_verdict')
    columns=original[split:end].splitlines()
    if len(columns)!=4*256: raise ValueError('Unexpected generated column group')
    parent=[original[:split]];stubs=[];names=[];pin_count=0
    for base in range(0,256,8):
        name=f'neon_qc267_signs_{base}'
        group=columns[4*base:4*(base+8)]
        inputs=sorted({int(k) for k in re.findall(r'updated\[(\d+)\]','\n'.join(group))})
        pin_count+=len(inputs)
        pins={signal:k for k,signal in enumerate(inputs)}
        header=f'module {name}(input wire clk,capture,input wire [{len(pins)-1}:0] pins,output wire [6143:0] bits);'
        body=[header]
        parent.append(f'    wire [6143:0] plane{base};')
        packed='{'+','.join(f'updated[{k}]' for k in reversed(inputs))+'}'
        parent.append(f'    {name} part{base}(clk,capture,{packed},plane{base});')
        for i in range(8):
            c=base+i
            statement=group[4*i]
            if f'col{c}(clk,capture,' not in statement: raise ValueError('Changed sign producer')
            body.append(re.sub(r'updated\[(\d+)\]',lambda m:f'pins[{pins[int(m[1])]}]',statement))
            for j in range(3):
                sl=256*(3*i+j)
                expected=f'    assign natural[{j}][{256*c}+:256]=column{c}[{256*j}+:256];'
                if group[4*i+1+j]!=expected: raise ValueError('Changed snapshot wiring')
                body.append(f'    assign bits[{sl}+:256]=column{c}[{256*j}+:256];')
                parent.append(f'    assign natural[{j}][{256*c}+:256]=plane{base}[{sl}+:256];')
        (work/f'rtl/{name}.sv').write_text('\n'.join(body)+'\nendmodule\n')
        names.append(name);stubs.append('(* black_box *) '+header+'\nendmodule')
    parent.append(original[end:])
    verdict=(work/'rtl/qc267_verdict.sv').read_text()
    needle='wire [1022:0] group_bits=interleaved[1023*scan_group+:1023];'
    if verdict.count(needle)!=1: raise ValueError('Unexpected BCH selector')
    # Preserve the original selection for all 64 values including the seven
    # out-of-range (X) addresses. Width 32 makes the native RAM/mux address
    # a concatenation; the pad at bit 1023 is never connected downstream.
    replacement="""wire [1022:0] group_bits;
        for(genvar bank=0;bank<32;bank=bank+1) begin : selector
            localparam W=bank==31 ? 31 : 32;
            wire [57*32-1:0] words;
            for(genvar g=0;g<57;g=g+1) begin : word_input
                assign words[32*g+:W]=interleaved[1023*g+32*bank+:W];
                if(W==31) assign words[32*g+31]=0;
            end
            wire [31:0] picked=words[32*scan_group+:32];
            assign group_bits[32*bank+:W]=picked[W-1:0];
        end"""
    for g in range(64):
        for bit in range(1023):
            bank,lane=divmod(bit,32)
            projected=None if g>=57 else 1023*g+32*bank+lane
            direct=None if 1023*g+bit>=58311 else 1023*g+bit
            if projected!=direct: raise ValueError('Selector map differs')
    (work/'rtl/terminal_verdict.sv').write_text(verdict.replace(needle,replacement))
    (work/'rtl/terminal_parent.sv').write_text('\n'.join(parent))
    header=verdict[:verdict.index(');')+2]
    stubs.append('(* black_box *) '+header+'\nendmodule')
    (work/'rtl/terminal_stubs.sv').write_text('\n'.join(stubs)+'\n')
    (work/'terminal-parts.txt').write_text('\n'.join(names)+'\n')
    return dict(column_groups=len(names),column_outputs=3*256*256,partition_input_wires=pin_count,
                checked_selector_bit_addresses=64*1023,original_bch_groups=57)


def main(snapshot):
    name='wp2-qc267-terminal-partitioned-synth'
    sources=[TCL,'tools/wp2_qc267_terminal_parts.py','vivado/internal-clock.xdc']
    work=stage(name,sources)
    manifest=json.loads((snapshot/'production.json').read_bytes())
    for f in ORIGINAL:
        if digest(snapshot/f)!=manifest['files'][f]: raise ValueError('Changed frozen terminal: '+f)
        (work/f).parent.mkdir(exist_ok=True)
        shutil.copyfile(snapshot/f,work/f)
    mapped=lower(work)
    generated=['rtl/terminal_parent.sv','rtl/terminal_stubs.sv','rtl/terminal_verdict.sv','terminal-parts.txt',
               *['rtl/'+m+'.sv' for m in (work/'terminal-parts.txt').read_text().splitlines()]]
    retries=run_synthesis(work,TCL,[])
    top='neon_qc267_final_signs'
    reports=[p.name for p in sorted(work.glob('*.rpt'))]
    from wp2_qc_batch_impl import utilization
    publish(name,work,[*sources,*ORIGINAL,*generated],['native.txt',top+'.dcp',*reports,*retries],
            dict(source='Vivado 2019.1 exact frozen terminal connections and equivalent bit-sliced BCH selection',
                 production_sha256=manifest['rtl_sha256'],mapping=mapped,resources=utilization(work/(top+'.rpt'))))
    for ext in ('.rpt','.dcp'):
        target=snapshot/(top+ext)
        if target.exists() and digest(target)!=digest(work/(top+ext)): raise ValueError('Different completed terminal at destination')
        shutil.copyfile(work/(top+ext),target.with_suffix('.incoming'+ext));target.with_suffix('.incoming'+ext).replace(target)
    pending=snapshot/'terminal-partition-proof.tmp'
    shutil.copyfile(ROOT/'results'/(name+'.json'),pending)
    pending.replace(snapshot/'terminal-partition-proof.json')


def prebuild_groups(destination):
    files=['tools/wp2_qc267_terminal_parts.py']
    work=stage('wp2-qc267-sign-group-synthesis',files)
    shared=[TCL,'vivado/internal-clock.xdc','rtl/qc267_sign_column.sv','terminal-parts.txt']
    groups=(destination/'terminal-parts.txt').read_text().splitlines()
    if len(groups)!=32 or groups!=[f'neon_qc267_signs_{8*k}' for k in range(32)]:
        raise ValueError('Unexpected terminal partition inventory')
    for f in [*shared,*['rtl/'+g+'.sv' for g in groups]]:
        dst=work/f;dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(destination/f,dst)
        if digest(dst)!=digest(destination/f): raise ValueError('Mismatched physical partition input')
    original=(work/TCL).read_text()
    procedure=original[:original.index('synth_part $part neon_qc267_verdict')]
    body='''
set target [file normalize [lindex $argv 0]]
set f [open terminal-parts.txt r]
set groups [split [string trim [read $f]] "\\n"]
close $f
foreach group [lreverse $groups] {
    if {[file exists [file join $target $group.dcp]]} {continue}
    synth_part $part $group [list rtl/qc267_sign_column.sv rtl/$group.sv]
    if {![file exists [file join $target $group.dcp]]} {
        file copy -force $group.rpt [file join $target $group.rpt]
        file copy -force $group.dcp [file join $target $group.helper.dcp]
        file rename -force [file join $target $group.helper.dcp] [file join $target $group.dcp]
    }
}
'''
    script='vivado/prebuild-terminal.tcl'
    (work/script).write_text(procedure+body)
    run_synthesis(work,script,[str(destination)])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('snapshot',type=Path)
    p.add_argument('--prebuild-groups',action='store_true')
    args=p.parse_args()
    if args.prebuild_groups: prebuild_groups(args.snapshot)
    else: main(args.snapshot)

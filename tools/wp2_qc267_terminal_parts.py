"""Lower the frozen terminal into bounded native synthesis partitions."""
import argparse
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile
from common import ROOT,digest,run_synthesis,stage
from wp2_hardware import publish


ORIGINAL=['rtl/qc267_final_signs.sv','rtl/qc267_control.sv','rtl/qc267_sign_column.sv',
          'rtl/qc267_syndrome.sv','rtl/qc_matrix_geometry.svh','rtl/qc_outer_probe.sv',
          'rtl/qc_outer_masks.svh','rtl/qc267_verdict.sv']
TCL='vivado/qc267_terminal_parts.tcl'
VERDICT_TCL='vivado/qc267_verdict_parts.tcl'


def specialize_verdict(parent,verdict):
    match=re.search(r'neon_qc267_verdict\s*#\(([^\n]+?)\)\s+checks\(',parent)
    if not match: raise ValueError('Missing production verdict parameters')
    settings={name:int(value) for name,value in re.findall(r'\.(\w+)\((\d+)\)',match[1])}
    header=verdict[:verdict.index(')(')+1]
    defaults={name:int(value) for name,value in re.findall(r'(\w+)=(\d+)',header)}
    if 'SNAP' not in settings or settings.keys()-defaults.keys():
        raise ValueError('Unrecognized production verdict parameters')
    for name,value in settings.items():
        header,count=re.subn(r'\b'+name+r'=\d+',f'{name}={value}',header)
        if count!=1: raise ValueError('Ambiguous verdict parameter '+name)
    return header+verdict[verdict.index(')(')+1:],{**defaults,**settings}


def verdict_partitions(work,verdict):
    # Identical 32-bit selectors are synthesized once and linked at every
    # real use. Each selector has the same variable-part-select as the RTL.
    pick='neon_qc267_bch_pick32'
    cut='neon_qc267_hard_slice32'
    bch=f'''module {pick}(input wire [5:0] group_no,input wire [1823:0] words,output wire [31:0] chosen);
    assign chosen=words[32*group_no+:32];
endmodule
'''
    slice_rtl=f'''module {cut}(input wire [1:0] slot,input wire [2:0] slice,
    input wire [767:0] words,output wire [31:0] chosen);
    wire [255:0] column=slot==0 ? words[255:0] : slot==1 ? words[511:256] : words[767:512];
    assign chosen=column[32*slice+:32];
endmodule
'''
    for name,content in [(pick,bch),(cut,slice_rtl)]: (work/f'rtl/{name}.sv').write_text(content)
    selector='wire [31:0] picked=words[32*scan_group+:32];'
    block='''wire [255:0] block=slot==0 ? natural0[256*c+:256] :
                           slot==1 ? natural1[256*c+:256] : natural2[256*c+:256];
        assign signs[32*c+:32]=block[32*slice+:32];'''
    if verdict.count(selector)!=1 or verdict.count(block)!=1: raise ValueError('Changed terminal partition boundary')
    verdict=verdict.replace(selector,f'wire [31:0] picked;{pick} bch_select(scan_group,words,picked);')
    verdict=verdict.replace(block,f'''{cut} choose_slice(slot,slice,
            {{natural2[256*c+:256],natural1[256*c+:256],natural0[256*c+:256]}},signs[32*c+:32]);''')
    (work/'rtl/terminal_verdict_parts.sv').write_text(verdict)
    leaves={pick:f'rtl/{pick}.sv',cut:f'rtl/{cut}.sv',
            'neon_qc267_syndrome':'rtl/qc267_syndrome.sv','neon_qc_outer_probe':'rtl/qc_outer_probe.sv'}
    stubs=[]
    for name,file in leaves.items():
        rtl=(work/file).read_text()
        header=rtl[rtl.index('module '+name):rtl.index(');',rtl.index('module '+name))+2]
        stubs.append('(* black_box *) '+header+'\nendmodule')
    (work/'rtl/verdict_stubs.sv').write_text('\n'.join(stubs)+'\n')
    return ['rtl/terminal_verdict_parts.sv','rtl/verdict_stubs.sv',leaves[pick],leaves[cut]]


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
    specialized,settings=specialize_verdict(original,verdict.replace(needle,replacement))
    (work/'rtl/terminal_verdict.sv').write_text(specialized)
    (work/'rtl/terminal_parent.sv').write_text('\n'.join(parent))
    header=verdict[:verdict.index(');')+2]
    stubs.append('(* black_box *) '+header+'\nendmodule')
    (work/'rtl/terminal_stubs.sv').write_text('\n'.join(stubs)+'\n')
    (work/'terminal-parts.txt').write_text('\n'.join(names)+'\n')
    return dict(column_groups=len(names),column_outputs=3*256*256,partition_input_wires=pin_count,
                checked_selector_bit_addresses=64*1023,original_bch_groups=57,verdict_parameters=settings)


def main(snapshot,cache=None,resume_verdict=None):
    name='wp2-qc267-terminal-partitioned-synth'
    sources=[TCL,VERDICT_TCL,'tools/wp2_qc267_terminal_parts.py','vivado/internal-clock.xdc']
    work=stage(name,sources)
    manifest=json.loads((snapshot/'production.json').read_bytes())
    for f in ORIGINAL:
        if digest(snapshot/f)!=manifest['files'][f]: raise ValueError('Changed frozen terminal: '+f)
        (work/f).parent.mkdir(exist_ok=True)
        shutil.copyfile(snapshot/f,work/f)
    mapped=lower(work)
    more=verdict_partitions(work,(work/'rtl/terminal_verdict.sv').read_text())
    generated=['rtl/terminal_parent.sv','rtl/terminal_stubs.sv','rtl/terminal_verdict.sv','terminal-parts.txt',
               *more,*['rtl/'+m+'.sv' for m in (work/'terminal-parts.txt').read_text().splitlines()]]
    cache_record={}
    if cache:
        for path in ('rtl/qc267_sign_column.sv','vivado/internal-clock.xdc','terminal-parts.txt'):
            if digest(work/path)!=digest(cache/path): raise ValueError('Different cached sign design: '+path)
        for m in (work/'terminal-parts.txt').read_text().splitlines():
            path=f'rtl/{m}.sv'
            if digest(work/path)!=digest(cache/path): raise ValueError('Different captured sign pins: '+m)
            if not (cache/(m+'.dcp')).is_file(): continue
            with ZipFile(cache/(m+'.dcp')) as checkpoint:
                if checkpoint.testzip() is not None: raise ValueError('Damaged cached signs: '+m)
            for ext in ('.rpt','.dcp'):
                f=m+ext;shutil.copyfile(cache/f,work/f);cache_record[f]=digest(work/f)
    (work/'cached-signs.json').write_text(json.dumps(cache_record,indent=2)+'\n')
    if resume_verdict:
        for f in [*ORIGINAL,*more,'rtl/terminal_verdict.sv','vivado/internal-clock.xdc']:
            if digest(work/f)!=digest(resume_verdict/f): raise ValueError('Changed verdict partition input: '+f)
        modules=['neon_qc267_bch_pick32','neon_qc267_hard_slice32','neon_qc267_syndrome','neon_qc_outer_probe']
        artifacts=[m+ext for m in modules for ext in ('.dcp','.rpt','.edf')]
        artifacts+=['verdict-shell.edf','verdict-shell.dcp','verdict-instances.txt']
        expected={modules[0]:96,modules[1]:256,modules[2]:1,modules[3]:3}
        from collections import Counter
        found=Counter(line.split()[-1] for line in (resume_verdict/'verdict-instances.txt').read_text().splitlines())
        if found!=expected: raise ValueError('Unexpected specialized verdict leaf census')
        for f in artifacts:
            if f.endswith('.dcp'):
                with ZipFile(resume_verdict/f) as z:
                    if z.testzip() is not None: raise ValueError('Damaged native verdict checkpoint: '+f)
            shutil.copyfile(resume_verdict/f,work/f)
            if digest(work/f)!=digest(resume_verdict/f): raise ValueError('Changed copied verdict artifact: '+f)
        shutil.copyfile(resume_verdict/'native.txt',work/'native-verdict-first-link.txt')
    verdict_retries=run_synthesis(work,VERDICT_TCL,['resume'] if resume_verdict else [])
    shutil.copyfile(work/'native.txt',work/'native-verdict.txt')
    for i,f in enumerate(verdict_retries):
        shutil.copyfile(work/f,work/f'verdict-attempt-{i+1}.txt')
    retries=run_synthesis(work,TCL,[])
    top='neon_qc267_final_signs'
    reports=[p.name for p in sorted(work.glob('*.rpt'))]
    from wp2_qc_batch_impl import utilization
    publish(name,work,[*sources,*ORIGINAL,*generated],['native.txt','native-verdict.txt','cached-signs.json',top+'.dcp',
            *(['native-verdict-first-link.txt'] if resume_verdict else []),
            *reports,*retries,*[f'verdict-attempt-{i+1}.txt' for i in range(len(verdict_retries))]],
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
    p.add_argument('--cache-columns',type=Path,help='reuse eight-column sign captures with identical source and port mapping')
    p.add_argument('--resume-verdict',type=Path,help='reuse a completed native verdict shell and its four identically specialized leaf designs')
    args=p.parse_args()
    if args.prebuild_groups: prebuild_groups(args.snapshot)
    else: main(args.snapshot,args.cache_columns,args.resume_verdict)

"""Scatter a received column pair into narrow first-use memories in the 16-lane helper."""
import argparse
import json
from common import DEFAULT_BIN, ROOT, digest, run_synthesis, run_tool, stage
from wp2_hardware import XDC, publish
from wp2_qc_batch_impl import utilization
from wp2_qc_link_banks import allocation


TABLE='rtl/qc_scatter_layout.svh'
RTL='rtl/qc_channel_scatter.sv'


def plan():
    rows,links=allocation()
    first=[min((a for a in links if a['column']==c),key=lambda a:a['consumer']) for c in range(256)]
    # With one incoming pair per transfer, input RAMs may use an arbitrary
    # permanent partition. A perfect matching guarantees a port for all
    # four destination fragments on each scatter clock.
    order=sorted(range(128),key=lambda p:(min(first[2*p+j]['consumer'] for j in range(2)),p))
    left,right=order[::2],order[1::2]
    partner={}
    def augment(pair,seen):
        for other in right:
            if other in seen or any(first[2*pair+j]['bank']==first[2*other+j]['bank'] for j in range(2)): continue
            seen.add(other)
            if other not in partner or augment(partner[other],seen):
                partner[other]=pair
                return True
        return False
    if not all(augment(p,set()) for p in left): raise ValueError('No conflict-free input pair matching')
    pairs=sorted(((a,b) for b,a in partner.items()),key=lambda pair:min(order.index(p) for p in pair))
    positions=[0]*128
    for addr,pair in enumerate(pairs):
        for side,p in enumerate(pair): positions[p]=64*side+addr
        for par in (0,1):
            if len({first[2*p+par]['bank'] for p in pair})!=2: raise ValueError('Local channel write port conflict')
    functions={'qc_scatter_place':positions, 'qc_scatter_pair':[p for pair in pairs for p in pair]}
    h=[]
    for name,values in functions.items():
        h+=['function automatic [6:0] '+name+'(input integer i);','    case(i)']
        h+=[f"        {i}: {name}=7'd{v};" for i,v in enumerate(values)]
        h+=['        default: '+name+'=0;','    endcase','endfunction']
    (ROOT/TABLE).write_bytes(('\n'.join(h)+'\n').encode())
    record={'source':'Exact two-pair matching on the frozen first-use bank map','pair_groups':pairs,
            'read_conflicts':0,'local_write_conflicts':0,'ticks_with_four_fragments':1024,
            'link_rom_sha256':digest(ROOT/'rtl/qc_link_banks.mem'),'layout_sha256':digest(ROOT/TABLE)}
    (ROOT/'results/wp2-qc-scatter-plan.json').write_bytes((json.dumps(record,indent=2)+'\n').encode())
    return rows,first


def run(physical,helper=False,fold=False,word_count=2):
    import random
    files=[RTL,TABLE,'rtl/qc_link_banks.mem','rtl/qc_link_layout.svh','rtl/qc_matrix_geometry.svh',
           'results/wp2-qc-scatter-plan.json','tools/wp2_qc_scatter.py']
    if fold and not helper: raise ValueError('Folded decision storage belongs to the complete helper')
    if word_count!=2 and (not helper or physical): raise ValueError('Multiple hard-decision words require a helper simulation')
    fold_tag={0:'',1:'folded-',2:'scanned-'}[fold]
    name='wp2-qc-scatter16-'+('helper-' if helper else '')+fold_tag+(f'{word_count}words-' if word_count!=2 else '')+('synth' if physical else 'xsim')
    spec=json.loads((ROOT/files[5]).read_bytes())
    if digest(ROOT/TABLE)!=spec['layout_sha256'] or digest(ROOT/files[2])!=spec['link_rom_sha256']:
        raise ValueError('Input scatter and first-use map differ')
    if helper:
        files+=['rtl/'+f for f in ('qc_min_sum_lane.sv','qc_wide_post.sv','qc_link_update.sv','qc_matrix_bank.sv',
                                     'qc_outer_probe.sv','qc_matrix_engine.sv','qc_outer_masks.svh','qc_load_cases.svh','qc_link_slots.mem')]
    if fold: files.append('rtl/qc_hard_snapshot16.sv')
    if fold==2: files.append('rtl/qc_scan_syndrome16.sv')
    tb='sim/tb_qc_scatter_helper.sv' if helper else 'sim/tb_qc_scatter.sv';tcl='vivado/qc_storage_cut.tcl'
    work=stage(name,files+([tcl,XDC] if physical else [tb]))
    if physical:
        mode='scatter16-helper'+{0:'',1:'-folded',2:'-scanned'}[fold] if helper else 'scatter16'
        retries=run_synthesis(work,tcl,[mode])
        publish(name,work,files+[tcl,XDC],['utilization.rpt','hierarchy.rpt','storage.dcp','native.txt',*retries],
                dict(source=('Vivado 2019.1 synthesis, real 16-lift QC helper with compact channel, 4 contexts and seventh-pass probe' if helper
                             else 'Vivado 2019.1 technology synthesis, entire narrow channel input including staging and all operand banks'),
                     contexts=4,read_lifts=16,folded_decisions=fold,metrics=utilization(work/'utilization.rpt')))
        return
    if helper:
        from wp2_qc_full import get_vectors
        folder=get_vectors(True,True,True)
        channel=(folder/'channel.bin').read_bytes();outer=(folder/'outer.bin').read_bytes()
        passes=(folder/'ordered.bin').read_bytes()
        chosen=[0,5]
        if word_count==6:
            inner=(get_vectors(True)/'ordered.bin').read_bytes()
            skipped=next(i for i,(a,b) in enumerate(zip(inner,passes)) if a==7 and b==6 and i not in chosen)
            chosen.append(skipped)
            chosen+=[i for i in range(255) if i not in chosen][:3]
        (work/'word-count.txt').write_text(str(word_count)+'\n',encoding='ascii')
        with (work/'input.hex').open('w',encoding='ascii',newline='\n') as source,(work/'outer.hex').open('w',encoding='ascii',newline='\n') as expected:
            for w in chosen:
                for offset in range(0,65536,512):
                    values=channel[w*65536+offset:w*65536+offset+512]
                    source.write(''.join(format(v&15,'x') for v in reversed(values))+'\n')
                expected.write(f'{passes[w]}\n')
                hard=outer[w*58112:(w+1)*58112]
                for k in range(0,58112,1023):
                    expected.write(f'{sum(v<<j for j,v in enumerate(hard[k:k+1023])):x}\n')
        run_tool(DEFAULT_BIN,'xvlog',['--sv',*[f for f in files if f.endswith('.sv')],tb],work,'compile.txt')
        bench={0:'tb_qc_scatter_helper',1:'tb_qc_scatter_folded',2:'tb_qc_scatter_scanned'}[fold]
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps',bench,'-s','helper'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['helper','-R'],work,'sim.txt')
        marker=f'NEON_SCATTER_HELPER_PASS words={word_count} llrs={word_count*65536} hard_bits={word_count*58112}'
        if marker not in (work/'sim.txt').read_text(errors='replace'): raise ValueError('Incomplete real helper comparison')
        publish(name,work,files+[tb],['word-count.txt','input.hex','outer.hex','compile.txt','elab.txt','sim.txt'],
                dict(source='Native XSim, actual six-bit QC helper, all decoded hard decisions vs independent receive decoder',
                     noise_seed=28570723,frame_words_zero_based=chosen,passes=[passes[w] for w in chosen],llrs=word_count*65536,
                     verified_outer_input_bits=word_count*58112,mismatched_hard_bits=0,folded_decisions=bool(fold),
                     streamed_syndrome=fold==2,application_port_measured=False))
        return
    rows,links=allocation()
    first={a['column']:a for a in sorted(links,key=lambda a:-a['consumer'])}
    rng=random.Random(0x31ad16)
    inputs=[[rng.randrange(16) for _ in range(65536)] for _ in range(6)]
    with (work/'input.hex').open('w',encoding='ascii',newline='\n') as source, (work/'reads.hex').open('w',encoding='ascii',newline='\n') as expected:
        for values in inputs:
            for p in range(128):
                source.write(''.join(format(v,'x') for v in reversed(values[p*512:(p+1)*512]))+'\n')
            for r,row in enumerate(rows):
                for g in range(16):
                    packed=mask=0
                    for col,shift in row:
                        a=first[col]
                        if a['consumer']!=r: continue
                        bank=a['bank'];mask|=((1<<64)-1)<<(64*bank)
                        for j in range(16): packed|=values[256*col+(16*g+j+shift)%256]<<(64*bank+4*j)
                    expected.write(f'{mask:x} {packed:x}\n')
    run_tool(DEFAULT_BIN,'xvlog',['--sv',RTL,tb],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc_scatter','-s','scatter'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['scatter','-R'],work,'sim.txt')
    if 'NEON_SCATTER_PASS words=6 comparisons=393216' not in (work/'sim.txt').read_text(errors='replace'):
        raise ValueError((work/'sim.txt').read_text(errors='replace')[-1200:])
    publish(name,work,files+[tb],['input.hex','reads.hex','compile.txt','elab.txt','sim.txt'],
            dict(source='Native XSim, natural-index signed-nibble scoreboard including overlapping read and scatter',
                 contexts=4,words=6,checked_channel_llrs=393216,bit_mismatches=0))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=('plan','xsim','synth'));p.add_argument('--helper',action='store_true')
    storage=p.add_mutually_exclusive_group()
    storage.add_argument('--fold-hard',dest='fold_hard',action='store_const',const=1)
    storage.add_argument('--scan-syndrome',dest='fold_hard',action='store_const',const=2)
    p.set_defaults(fold_hard=0)
    p.add_argument('--helper-words',type=int,choices=(2,6),default=2)
    args=p.parse_args();mode=args.mode
    if mode=='plan': plan()
    else: run(mode=='synth',args.helper,args.fold_hard,args.helper_words)

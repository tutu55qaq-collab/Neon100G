"""Drive real received words through the single-read, word-parallel, six-round check pipeline."""
import argparse
import json
from pathlib import Path
import re
from common import DEFAULT_BIN,ROOT,digest,run_tool,stage
from wp2_hardware import XDC, publish
from wp2_qc_full import get_vectors
from wp2_qc_link_banks import allocation, install_plan, plan_sources
from wp2_qc_lane import oracle,packed


WORD_RTL=['rtl/qc_min_sum_lane.sv','rtl/qc_wide_post.sv','rtl/qc_link_update.sv','rtl/qc_batch_word.sv']


def synthesize_word(strided=False,variant='original'):
    grouped=variant!='original'
    name='wp2-qc-batch-word8'+('-strided' if strided else '')+('-'+variant if grouped else '')+'-synth'
    tcl='vivado/qc_storage_cut.tcl'
    files=WORD_RTL+['rtl/qc_link_layout.svh',XDC,tcl,'tools/wp2_qc_batch_update.py']
    if grouped:
        tables,receipt,extra=plan_sources(variant)
        files+=tables+[receipt,*extra,'tools/wp2_qc_link_banks.py','results/wp2-qc-base.txt']
    work=stage(name,files)
    if grouped: install_plan(work,variant,allocation()[1])
    mode='word8-strided' if strided else 'word8'
    retries=[]
    for attempt in range(3):
        try:
            run_tool(DEFAULT_BIN,'vivado',['-mode','batch','-nolog','-nojournal','-source',tcl,'-tclargs',mode],work,'native.txt')
            break
        except RuntimeError:
            log=work/'native.txt'
            missing=re.search(r'couldn\'t read file "([^"]+\.tcl)"',log.read_text(errors='replace'))
            if not missing or not Path(missing[1]).is_file() or attempt==2: raise
            saved=f'native-attempt-{attempt+1}.txt';log.rename(work/saved);retries.append(saved)
    report=(work/'utilization.rpt').read_text(errors='replace')
    totals={}
    for key,label in [('lut','CLB LUTs'),('ff','CLB Registers'),('dsp','DSPs'),('uram','URAM'),('bram36','Block RAM Tile')]:
        found=re.search(r'^\|\s*'+label+r'\s*\*?\s*\|\s*([\d,.]+)',report,re.M)
        if not found: raise ValueError('Missing utilization field '+label)
        totals[key]=float(found[1].replace(',',''))
    publish(name,work,files,['utilization.rpt','hierarchy.rpt','storage.dcp','native.txt',*retries],dict(
            source='Vivado 2019.1 technology synthesis of one complete word data path of the 33-word QC engine',
            lanes=8,metrics=totals,lift_order='strided' if strided else 'adjacent',bank_plan=variant,grouped_banks=grouped,replicas_in_264_lane_batch=33,application_port_measured=False,
            excludes='shared hard memories, address control, admission, syndrome and application backend'))


def test(words,strided=False,state38=False,variant='original'):
    grouped=variant!='original'
    cfg=json.loads((ROOT/'results/wp2-qc-batch-plan.json').read_bytes())
    case=next(c for c in cfg['cases'] if c['check_lanes']==264 and c['lift_order']==('strided' if strided else 'adjacent'))
    if case['schedule']['bubbles_per_pass']: raise ValueError('Selected ordering needs inter-layer bubbles')
    if digest(ROOT/'rtl/qc_batch_layout.svh')!=cfg['controller_rom_sha256']: raise ValueError('Stale hardware schedule')
    rtl=WORD_RTL+['rtl/qc_state38.sv','rtl/qc_batch_update.sv']
    tables=['rtl/'+s for s in ('qc_batch_layout.svh','qc_link_layout.svh','qc_link_banks.mem','qc_link_slots.mem')]
    tb='sim/tb_qc_batch_update.sv';name=f'wp2-qc-batch{words}x8-'+('strided-' if strided else '')+('state38-' if state38 else '')+(variant+'-' if grouped else '')+'word-update-xsim'
    files=rtl+tables+[tb,'tools/wp2_qc_batch_update.py','tools/wp2_qc_batch_plan.py','tools/wp2_qc_lane.py',
                      'tools/wp2_qc_link_banks.py','results/wp2-qc-batch-plan.json','results/wp2-qc-base.txt']
    if grouped:
        group_tables,receipt,extra=plan_sources(variant)
        files+=group_tables+[receipt,*extra]
    work=stage(name,files);rows,links=allocation()
    if grouped: install_plan(work,variant,links)
    (work/'batch-config.svh').write_bytes(f'localparam WORDS={words},STRIDED={int(strided)},STATE38={int(state38)};\n'.encode())
    data=get_vectors(False,False,True)
    rx=(data/'channel.bin').read_bytes();hard=(data/'outer.bin').read_bytes()
    chosen=[0,5] if words==2 else list(range(words))
    variables=[[v if v<128 else v-256 for v in rx[w*65536:(w+1)*65536]] for w in chosen]
    with (work/'seed.txt').open('w',encoding='ascii',newline='\n') as seed:
        for col in range(256):
            link=min((a for a in links if a['column']==col),key=lambda a:a['consumer'])
            r=link['producer'];shift=rows[r][link['write_edge']][1]
            for g in range(32):
                positions=[(g+32*j if strided else 8*g+j) for j in range(8)]
                beat=packed([v[col*256+(z+shift)%256] for v in variables for z in positions],6)
                seed.write(f"{link['bank']} {r} {g} {beat:x}\n")
    states={};clamps=0
    incoming=[sorted((a for a in links if a['consumer']==r),key=lambda a:a['bank']) for r in range(29)]
    with (work/'responses.txt').open('w',encoding='ascii',newline='\n') as out:
        for turn in range(6):
            for r,edges in enumerate(incoming):
                for step in range(32):
                    g=(case['schedule']['start_group'][r]+step)%32;post=msg=0
                    for w,v in enumerate(variables):
                        for j in range(8):
                            z=g+32*j if strided else g*8+j
                            addresses=[256*e['column']+(z+rows[r][e['read_edge']][1])%256 for e in edges]
                            values=[v[index] for index in addresses]+[0]*(29-len(edges))
                            updated,state=oracle(values,states.get((w,r,z),0),len(edges))
                            clamps+=sum(abs(value)>31 for value in updated[:len(edges)])
                            updated=[max(-31,min(31,value)) for value in updated]
                            for address,value in zip(addresses,updated): v[address]=value
                            states[w,r,z]=state;lane=w*8+j
                            post|=packed(updated,7)<<(203*lane);msg|=state<<(40*lane)
                    out.write(f'{turn} {r} {g} {len(edges)} {post:x} {msg:x}\n')
    for i,w in enumerate(chosen):
        decisions=bytes(variables[i][(257*k)%58112]<0 for k in range(58112))
        if decisions!=hard[w*58112:(w+1)*58112]: raise ValueError('Independent natural-index decoder disagrees')
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*rtl,tb],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps','tb_qc_batch_update','-s','batch'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['batch','-R'],work,'sim.txt')
    log=(work/'sim.txt').read_text(errors='replace')
    marker=re.search(r'NEON_BATCH_PASS ([^\r\n]+)',log)
    if not marker: raise ValueError(log[-1600:])
    counters={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',marker[1])}
    if counters['active_edges']!=212480*6*words: raise ValueError('Incomplete six-pass coverage')
    publish(name,work,files,['batch-config.svh','seed.txt','responses.txt','compile.txt','elab.txt','sim.txt'],
            dict(source='Vivado 2019.1 XSim, real six-pass word-parallel check engine, channel initialization precedes measurement',
                 component='inner update pipeline',counters=counters,clamped_writes=clamps,lanes=words*8,lift_order=case['lift_order'],grouped_banks=grouped,stored_check_state_bits=38 if state38 else 40,application_port_measured=False,
                 posterior_and_message_mismatches=0,terminal_outer_input_mismatches=0,
                 terminal_outer_input_bits=words*58112,channel_sha256=digest(data/'channel.bin')))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--words',type=int,choices=(2,33),default=2)
    p.add_argument('--word-synth',action='store_true');p.add_argument('--strided',action='store_true');p.add_argument('--state38',action='store_true')
    plans=p.add_mutually_exclusive_group()
    plans.add_argument('--grouped',dest='variant',action='store_const',const='grouped')
    plans.add_argument('--near',dest='variant',action='store_const',const='near')
    p.set_defaults(variant='original')
    args=p.parse_args()
    if args.word_synth: synthesize_word(args.strided,args.variant)
    else: test(args.words,args.strided,args.state38,args.variant)

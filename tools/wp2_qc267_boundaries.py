"""Isolate first-use slot alignment and every lifted on-chip QC syndrome bit."""
import argparse
from array import array
from hashlib import sha256
import json
import struct
from zipfile import ZipFile

from common import DEFAULT_BIN,ROOT,digest,run_tool,stage
from wp2_hardware import publish
from wp2_qc267_geometry import PHASE_FRONTS,bank_options,write_interfaces
from wp2_qc_recycling_awgn import physical_layout,write_geometry


def first_traffic(work,words,slots,warmup=0):
    from random import Random
    rng=Random(267)
    puts={};grants={};last=[];tick=warmup
    for word in range(words):
        for pair in range(128):
            if word%4==1: tick+=rng.randrange(4)
            if pair in (31,63,95) and word%5==0: tick+=17
            puts[tick]=(pair,(14+word)%16)
            tick+=1
        last.append(tick-1)
        if word%6==4: tick+=93
    allocated=[]
    earliest=last[3]+85
    for w,finish in enumerate(last):
        grant=84*((max(earliest,finish+85)+83)//84)
        lane=(w+w//5)%3;tag=14+w
        grants[grant]=1<<lane|1<<(3+lane)|tag<<(6+16*lane)|1<<(54+3*lane)
        allocated.append((grant,lane));earliest=grant+84
    limit=allocated[-1][0]+750
    with (work/'first-traffic.hex').open('w') as f:
        f.write(f'{words} {limit}\n')
        for t in range(limit):
            pair,slot=puts.get(t,(0,0))
            f.write(f'{int(t in puts):x} {pair:x} {slot:x} {grants.get(t,0):x}\n')
    return allocated,dict(tag_base=14,slot_wraps=(14%slots+words-1)//slots,
        input_idle_cycles_before_last=last[-1]+1-len(puts),
        consecutive_visit_grants=sum(b[0]-a[0]==84 for a,b in zip(allocated,allocated[1:])))


def first_vectors(work,raw,words,grants):
    with (work/'pairs.hex').open('w') as target:
        for pos in range(0,words*32768,256): target.write(raw[pos:pos+256][::-1].hex()+'\n')
    with (work/'geometry.bin').open('rb') as f:
        _,count=struct.unpack('<ii',f.read(8));f.seek(4*count*(1+3*84),1)
        clocks=array('i');clocks.fromfile(f,2*7424)
        pins=array('i');pins.fromfile(f,7*29*7424)
    events=[];coverage=set()
    for c in range(7424):
        p=7*29*c;mask=0;values=[0]*words
        for e in range(29):
            v=pins[p+7*e]
            if v>=0 and pins[p+7*e+5]==1:
                if v in coverage: raise ValueError('Repeated first-use variable')
                coverage.add(v);mask|=1<<e
                for j in range(words): values[j]|=((raw[j*32768+v//2]>>(4*(v%2)))&15)<<(4*e)
        if mask:
            for j,(grant,lane) in enumerate(grants):
                events.append((grant+84+clocks[2*c],clocks[2*c+1],lane,mask,values[j]))
    if len(coverage)!=65536: raise ValueError('Missing first-use variable')
    with (work/'first-pins.hex').open('w') as target:
        for t,u,j,m,v in sorted(events): target.write(f'{t} {u} {j} {m:x} {v:x}\n')


def run(kind,tiled=False,traffic=False,slots=16):
    plan=ROOT/'sim/vectors/qc267-superframes.json'
    manifest=json.loads(plan.read_bytes())
    archive=plan.with_suffix('.zip')
    if digest(archive)!=manifest['bundle_sha256']: raise ValueError('Changed frozen Q4 superframe')
    with ZipFile(archive) as z: raw=z.read('adaptive-q4.bin')
    if sha256(raw).hexdigest()!=manifest['files']['adaptive-q4.bin']['sha256']: raise ValueError('Changed soft values')
    variant='-'+tiled if isinstance(tiled,str) else '-tiled' if tiled else ''
    if slots!=16: variant+=f'-slots{slots}'
    name='wp2-qc267-'+kind+variant+('-traffic' if traffic else '')+'-xsim';bench='tb_qc267_'+kind
    files=['sim/'+bench+'.sv','tools/wp2_qc267_boundaries.py','sim/vectors/qc267-superframes.json','results/wp2-qc-base.txt']
    if kind=='first_use':
        files+=['rtl/qc267_control.sv','tools/wp2_qc267_geometry.py']
        if tiled: files+=['rtl/qc267_tile_ingress.sv','tools/wp2_qc267_tiles.py']
        else: files+=['rtl/qc267_first_bank.sv']
        if tiled in PHASE_FRONTS: files+=['rtl/qc267_phase_ingress.sv']
    elif kind=='syndrome': files+=['rtl/qc267_syndrome.sv','rtl/qc_matrix_geometry.svh']
    else: files+=['rtl/qc267_retirement.sv']
    work=stage(name,files);extra=[]
    if kind=='first_use':
        layout_path,_=physical_layout(True,12,True);layout=json.loads(layout_path.read_bytes())
        write_geometry(work,layout);write_interfaces(work,layout['schedule'],tiled=tiled,slots=slots)
        files+=['rtl/qc267_first_use.sv']
        words=35 if traffic else 3
        if traffic: grants,conditions=first_traffic(work,words,slots)
        else: grants,conditions=[(420+84*j,j) for j in range(3)],{}
        first_vectors(work,raw,words,grants)
        marker=f'QC267_FIRST_PASS received_nibbles={65536*words} words={words}'
        counts=dict(checked_llrs=65536*words,received_words=words,all_first_use_variables=65536,
                    checked_pins='regular and both helper triplets',**conditions)
        extra=['geometry.bin','pairs.hex','first-pins.hex']
        if traffic: extra+=['first-traffic.hex']
    elif kind=='syndrome':
        rows=[[(int(k.split(':')[0]),int(k.split(':')[1])) for k in line.split()] for line in
              (work/'results/wp2-qc-base.txt').read_text().splitlines() if line and not line.startswith('#')]
        mask=(1<<256)-1
        with (work/'slices.hex').open('w') as sin,(work/'syndromes.hex').open('w') as expected:
            for w in range(5):
                values=[0]*256
                if w==1: values[255]=1<<247
                if w>1:
                    start=(w-2)*32768
                    for c in range(256):
                        data=raw[start+128*c:start+128*(c+1)]
                        values[c]=sum(((data[z//2]>>(4*(z%2)+3))&1)<<z for z in range(256))
                parity=[]
                for row in rows:
                    value=0
                    for col,s in row: value^=((values[col]>>s)|(values[col]<<(256-s)))&mask
                    parity.append(value)
                for k in range(15):
                    sin.write(f"{sum(((v>>(32*(k%8)))&0xffffffff)<<(32*c) for c,v in enumerate(values)):x}\n")
                for k in range(8):
                    expected.write(f"{sum(((v>>(32*k))&0xffffffff)<<(32*r) for r,v in enumerate(parity)):x}\n")
        marker='QC267_SYNDROME_PASS words=5 phases=40 checked_bits=37120'
        counts=dict(checked_syndrome_bits=37120,words=5,clean_words=1,single_error_words=1,received_hard_words=3)
        extra=['slices.hex','syndromes.hex']
    else:
        marker='QC267_RETIREMENT_PASS words=96 groups=5472'
        counts=dict(words=96,handshaken_groups=5472,retirement_order='descending within each triplet',
                    input_ticket_full_exercised=True,output_backpressure_exercised=True)
    rtl=[f for f in files if f.startswith('rtl/') and f.endswith('.sv')]
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*rtl,'sim/'+bench+'.sv'],work,'compile.txt')
    library=['-L','unisims_ver'] if tiled in ('mapped','diagonal','striped','indexed','fine') else []
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps',*library,
             'tb_qc267_first_traffic' if traffic else bench,'-s','boundary'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['boundary','-R'],work,'sim.txt')
    if marker not in (work/'sim.txt').read_text(errors='replace'): raise RuntimeError((work/'sim.txt').read_text()[-1200:])
    publish(name,work,files,['compile.txt','elab.txt','sim.txt',*extra],
            dict(source='Vivado 2019.1 native XSim component regression',boundary=kind,measured=counts,application_port_measured=False))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('kind',choices=('first_use','syndrome','retirement'))
    impl=p.add_mutually_exclusive_group()
    impl.add_argument('--tiled',action='store_true')
    bank_options(impl)
    p.add_argument('--traffic',action='store_true')
    p.add_argument('--input-slots',type=int,choices=(8,16),default=16)
    args=p.parse_args()
    variant=args.bank_geometry or args.tiled
    if (variant or args.traffic or args.input_slots!=16) and args.kind!='first_use': p.error('Bank options apply to first_use')
    run(args.kind,variant,args.traffic,args.input_slots)

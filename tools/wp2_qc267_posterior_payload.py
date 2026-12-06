"""Check the retirement and BCH data path at the actual final check-node pins."""
from array import array
import json
import re
import struct

from common import DEFAULT_BIN, ROOT, digest, run_tool, stage
from wp2_hardware import publish
from wp2_qc267_byte_syndromes import TABLE as GF, write_gf
from wp2_qc267_natural_bch import ROWS,TABLES,tables
from wp2_qc267_natural_payload import MODULES
from wp2_qc267_sign_store import RTL as CAPTURE, TABLE as LAYOUT, generate
from wp2_qc267_geometry import LEAD
from wp2_qc_recycling_awgn import physical_layout,write_geometry


TB='sim/tb_qc267_posterior_payload.sv'
RTL=[CAPTURE,'rtl/qc267_natural_retirement.sv','rtl/qc267_posterior_payload.sv',*MODULES]


def checked_file(name,filename):
    receipt=json.loads((ROOT/'results'/(name+'.json')).read_bytes())
    path=ROOT/'build'/name/filename
    if digest(path)!=receipt['evidence_sha256'][filename]: raise ValueError('Changed independent fixture '+filename)
    return path


def inputs(work):
    with (work/'geometry.bin').open('rb') as f:
        _,ports=struct.unpack('<ii',f.read(8));f.seek(4*ports*(1+3*84),1)
        clocks=array('i');clocks.fromfile(f,2*7424)
        table=array('i');table.fromfile(f,7*29*7424)
    connections=[]
    for check in range(7424):
        for edge in range(29):
            pos=7*(29*check+edge);v=table[pos]
            if v>=0 and table[pos+6]:
                connections.append((LEAD+8+clocks[2*check],3*(29*clocks[2*check+1]+edge),v//8,v%8))
    if len({8*b+k for _,_,b,k in connections})!=65536 or len(connections)!=65536: raise ValueError('Duplicated or missing final check producer')
    prefix='wp2-qc267-natural-payload-xsim'
    natural=checked_file(prefix,'natural-input.mem')
    app=checked_file(prefix,'parallel-app.mem')
    with app.open() as source:
        (work/'application.bin').write_bytes(bytes(int(next(source),16) for _ in range(1804288)))
    size=84*6*85+1100
    signs=[0]*size;control=[[0]*6 for _ in range(size)]
    with natural.open() as source:
        for cohort in range(85):
            words=[]
            for lane in range(3):
                # The final 256 bits of the 114th pair contain direct QC
                # parity positions and are outside the outer code.
                word=b''.join(int(next(source),16).to_bytes(64,'little') for _ in range(114))
                words.append(word.ljust(8192,b'\0'))
            start=6*84*cohort
            for lane in range(3):
                n=3*cohort+lane
                control[start+84*lane]=[1<<lane,1<<lane,0,n<<(16*lane),0,0]
            visit=start+3*84
            owners=sum((3*cohort+j)<<(16*j) for j in range(3))
            control[visit]=[7,0,0,owners,0,0]
            for delay,pin,byte,bit in connections:
                packed=((words[0][byte]>>bit)&1)|(((words[1][byte]>>bit)&1)<<1)|(((words[2][byte]>>bit)&1)<<2)
                signs[visit+delay]|=packed<<pin
            for lane in range(3):
                n=3*cohort+lane
                # Retire in reverse lane order, with all hard writes complete.
                t=visit+846+2-lane
                control[t]=[0,0,1<<lane,0,n<<(16*lane),(7 if n%4==0 else 6)<<(3*lane)]
    with (work/'posterior.hex').open('w') as out:
        for pins,ctl in zip(signs,control):
            out.write(' '.join(format(v,'x') for v in (pins,*ctl))+'\n')


def main():
    name='wp2-qc267-posterior-payload-xsim'
    files=RTL+[TB,'rtl/qc_outer_masks.svh','rtl/qc_outer_log.mem','rtl/qc_outer_roots.mem',
        'tools/wp2_qc267_posterior_payload.py','tools/wp2_qc267_sign_store.py','tools/wp2_qc267_natural_bch.py',
        'tools/wp2_qc267_byte_syndromes.py','tools/wp2_qc267_geometry.py','tools/wp2_qc267_stream_checks.py',
        'tools/wp2_qc_recycling_awgn.py','results/wp2-qc-base.txt']
    work=stage(name,files)
    layout=json.loads(physical_layout(True,10,True,24)[0].read_bytes())
    write_geometry(work,layout);generate(work,layout['schedule']);tables(work);write_gf(work)
    files += [LAYOUT,TABLES,ROWS,GF];inputs(work)
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*[f for f in RTL if f.endswith('.sv')],TB],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_posterior_payload','-s','posterior'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['posterior','-R'],work,'sim.txt')
    log=(work/'sim.txt').read_text(errors='replace')
    passed=re.search(r'QC267_POSTERIOR_PASS ([^\n]+)',log)
    if not passed: raise ValueError(log[-1500:])
    counts={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',passed[1])}
    record=dict(source='Native XSim, directed check-update pins and retirement schedules through actual natural RAM, BCH, CRC and 512-bit payload',
        native_counters=counts,checked_payload_byte_errors=0,includes_qc_arithmetic_and_stop=False,
        steady_business_gbps=448*3524*8*.3125/counts['window_ticks'])
    publish(name,work,files,['geometry.bin','posterior.hex','application.bin','compile.txt','elab.txt','sim.txt'],record)


if __name__=='__main__': main()

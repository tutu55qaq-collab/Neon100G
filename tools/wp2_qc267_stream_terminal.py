"""Check the complete production terminal against natural-order words and GF syndromes."""
import argparse
import json
import re

from common import DEFAULT_BIN,ROOT,run_tool,stage
from wp2_hardware import publish
from wp2_qc267_geometry import write_interfaces
from wp2_qc267_stream_checks import DELAY,GENERATED,LATENCY,fixture
from wp2_qc_recycling_awgn import physical_layout,write_geometry


BENCH='sim/tb_qc267_stream_terminal.sv'
FINAL='rtl/qc267_final_signs.sv'
RTL=['rtl/qc267_control.sv','rtl/qc267_sign_column.sv',DELAY,'rtl/qc267_stream_stop.sv',
     'rtl/qc_outer_probe.sv','rtl/qc267_stream_bch.sv']


def masks():
    def advance(x): return (x<<1)^(0x409 if x&512 else 0)
    a=b=1;result=[0]*20
    for pos in range(1023):
        value=a|(b<<10)
        for k in range(20): result[k]|=((value>>k)&1)<<pos
        a=advance(a);b=advance(advance(advance(b)))
    return result


def vectors(work,layout,snap,scan_offset):
    inputs,words,syndromes=fixture(work,layout,snap,terminal=True)
    sets=len(words)//3;scan=snap+scan_offset
    visit=layout['schedule']['visit_clocks']
    polynomial=masks();pieces=[];outer_clean=[]
    for word in words:
        raw=word.to_bytes(8192,'little')
        bch=[0]*57
        for k in range(58112):
            v=257*k%58112
            bch[k//1023]|=((raw[v//8]>>(v%8))&1)<<(k%1023)
        pieces.append(bch)
        outer_clean.append(all((group&mask).bit_count()%2==0 for group in bch for mask in polynomial))
    active=[7,5,7,2,7,7,3,7]
    sixth=[0,2,0,1,2,1,0,2]
    rows=[];inner_count=outer_count=scan_count=0
    for c in range(sets):
        slots=active[c]
        tags=sum((0xfff1+3*c+j&65535)<<(16*j) for j in range(3))
        passes=sum((6 if j==sixth[c] else (c+j)%5+1)<<(3*j) for j in range(3))
        any_bad=0
        for parity in syndromes[snap+LATENCY+84*c:snap+LATENCY+84*(c+1)]: any_bad|=parity
        clean=sum(int(all(not (any_bad>>(3*bit+j)&1) for bit in range(116)))<<j for j in range(3))
        rows.append((slots,tags,slots|(tags<<6)|(passes<<54),clean))
    with (work/'terminal.hex').open('w',encoding='ascii') as f:
        for t in range(84*(sets-1)+visit):
            current,p=divmod(t,84)
            grant=rows[current][2] if p==0 and current<sets else 0
            c,g=divmod(t-scan-1,84)
            valid=tags=hard=qm=qc=bm=bc=0
            if 0<=c<sets and g<57:
                valid,tags=rows[c][:2]
                hard=sum(pieces[3*c+j][g]<<(1023*j) for j in range(3))
                scan_count+=valid.bit_count()
            c,decision_phase=divmod(t-(visit-5),84)
            if 0<=c<sets and decision_phase==0:
                qm=rows[c][0];qc=qm&rows[c][3]
                bm=qm&(1<<sixth[c]);bc=bm if outer_clean[3*c+sixth[c]] else 0
                inner_count+=qm.bit_count();outer_count+=bm.bit_count()
            fields=(inputs[t] if t<len(inputs) else 0,grant,valid,tags,g if valid else 0,hard,qm,qc,bm,bc)
            f.write(' '.join(f'{x:x}' for x in fields)+'\n')
    return dict(constituents=scan_count,inner_decisions=inner_count,sixth_decisions=outer_count,
                live_sixth_outer_clean=sum(outer_clean[3*c+sixth[c]] for c in range(sets)),
                natural_words=len(words))


def main(groups,banked,partitioned):
    name=f'wp2-qc267-stream-terminal-g{groups}'+('-banked' if banked else '')+('-partitioned' if partitioned else '')+'-xsim'
    files=[*RTL,'rtl/qc_outer_masks.svh',BENCH,'tools/wp2_qc267_geometry.py',
           'tools/wp2_qc267_stream_checks.py','tools/wp2_qc267_stream_terminal.py',
           'tools/wp2_qc_recycling_fabric.py','tools/wp2_qc_recycling_awgn.py',
           'results/wp2-qc-base.txt','sim/vectors/qc267-superframes.json']
    if banked: files.append('tools/wp2_qc267_bch_banks.py')
    if partitioned: files.append('tools/wp2_qc267_stream_parts.py')
    work=stage(name,files)
    source,_=physical_layout(True,groups,True,24 if groups==10 else 8)
    layout=json.loads(source.read_bytes());write_geometry(work,layout)
    geo=write_interfaces(work,layout['schedule'],stream_checks=True,banked_hard=banked)
    from wp2_qc267_bch_banks import FILE,SCAN_DELAY
    extra=[FILE] if banked else []
    if partitioned:
        from wp2_qc267_stream_parts import partition
        extra,_=partition(work)
        files.append(FILE)
    counts=vectors(work,layout,geo['snapshot_offset'],SCAN_DELAY if banked else 0)
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*RTL,GENERATED,*extra,FINAL,BENCH],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_stream_terminal','-s','terminal'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['terminal','-R'],work,'sim.txt')
    log=(work/'sim.txt').read_text(errors='replace')
    hit=re.search(r'QC267_STREAM_TERMINAL_PASS groups=(\d+) inner=(\d+) sixth=(\d+)',log)
    if not hit or list(map(int,hit.groups()))!=[counts[k] for k in ('constituents','inner_decisions','sixth_decisions')]:
        raise ValueError(log[-1100:])
    publish(name,work,[*files,GENERATED,*extra,FINAL],['compile.txt','elab.txt','sim.txt','geometry.bin','terminal.hex'],
            dict(source='Native XSim of the complete terminal, natural-order BCH pieces, GF(1024) outer probes and all live QC decisions',
                 feedback_groups=groups,geometry=geo,**counts,mismatches=0))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--groups',type=int,choices=(10,12),default=10)
    parser.add_argument('--banked-hard',action='store_true')
    parser.add_argument('--partitioned',action='store_true')
    args=parser.parse_args();main(args.groups,args.banked_hard or args.partitioned,args.partitioned)

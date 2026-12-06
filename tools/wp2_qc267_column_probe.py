"""Generate and check the exact sixth-pass BCH verdict directly from natural columns."""
import argparse
from collections import defaultdict
import re

from common import DEFAULT_BIN,stage,run_synthesis,run_tool
from wp2_hardware import publish
from wp2_qc267_byte_syndromes import powers
from wp2_qc267_natural_bch import K,TCL
from wp2_qc_batch_impl import utilization


RTL='rtl/qc267_column_probe.sv'
TABLE='rtl/qc267_column_equations.svh'
TB='sim/tb_qc267_column_probe.sv'


def generate(work):
    alpha=powers();log={v:k for k,v in enumerate(alpha)};masks=defaultdict(int)
    coverage=set()
    for p in range(57):
        for s in range(4):
            c=4*p+s
            if c>=227: continue
            for q in range(227):
                d=(30*q)%227;z=(c-d)%227
                for extra in range(2):
                    offset=z+227*extra
                    if offset>=256: continue
                    k=256*q+offset
                    if k in coverage or (257*k)%K!=256*c+offset: raise ValueError('Invalid outer bit in four-column scan')
                    coverage.add(k)
                    # k-4*p determines the term in the current normalized state.
                    masks[k//1023,s,q,extra,(k-4*p)%1023]|=1<<p
    if len(coverage)!=K: raise ValueError('Incomplete sixth-pass verdict')
    grouped=[[] for _ in range(57)];lines=[]
    for n,((g,s,q,extra,exponent),mask) in enumerate(sorted(masks.items())):
        name=f'v{n}';src=(-30*q)%227
        lines+= [f"    localparam [56:0] MASK{n}=57'h{mask:x};",
                 f'    reg {name};always @(posedge clk) {name}<=MASK{n}[position[2]] && returned[{s}][{extra}][{src}];']
        grouped[g].append((name,exponent))
    for g,terms in enumerate(grouped):
        lines.append(f'    if(1) begin : group_{g}')
        lines.append('        reg [19:0] qsum,state;wire [19:0] next_state;')
        for half,e in enumerate((1,3)):
            for j in range(10):
                bit=10*half+j
                selected=[name for name,k in terms if (alpha[e*k%1023]>>j)&1]
                partial=[]
                for n in range(0,len(selected),6):
                    wire=f'p{bit}_{n//6}';partial.append(wire)
                    lines.append(f'        reg {wire};always @(posedge clk) {wire}<='+'^'.join(selected[n:n+6])+';')
                lines.append(f'        always @(posedge clk) qsum[{bit}]<='+'^'.join(partial)+';')
                feedback=[f'state[{10*half+i}]' for i in range(10) if alpha[(log[1<<i]-4*e)%1023]>>j&1]
                lines.append(f'        assign next_state[{bit}]=qsum[{bit}]^(position[5]==0 ? 1\'b0:('+'^'.join(feedback)+'));')
        lines+=['        always @(posedge clk) if(live[5]) state<=next_state;',
                f'        assign nonzero[{g}]=|state;','    end']
    (work/TABLE).write_text('\n'.join(lines)+'\n')
    return dict(scanned_columns=227,columns_per_beat=4,beats=57,weighted_terms=len(masks),unique_natural_bits=len(coverage))


def fixture(work):
    from random import Random
    alpha=powers();rng=Random(28570723);example=[]
    for index in range(57):
        # Build a genuine codeword by polynomial division exactly once per
        # constituent. The full and shortened lengths use the same generator.
        length=824 if index==56 else 1023
        bits=rng.getrandbits(length-20)<<20
        polynomial=1
        roots=sorted({(e*(1<<i))%1023 for e in (1,3) for i in range(10)})
        coefficients=[1];logs={v:k for k,v in enumerate(alpha)}
        for r in roots:
            out=[0]*(len(coefficients)+1)
            for j,v in enumerate(coefficients):
                if v: out[j]^=alpha[(logs[v]+r)%1023]
                out[j+1]^=v
            coefficients=out
        if set(coefficients)-{0,1}: raise ValueError('BCH divisor is not binary')
        polynomial=sum(v<<i for i,v in enumerate(coefficients))
        remainder=bits
        while remainder.bit_length()>20: remainder^=polynomial<<(remainder.bit_length()-21)
        example.append(bits^remainder)
    with (work/'probe.hex').open('w') as stimuli,(work/'expected.mem').open('w') as expected:
        for n in range(40):
            word=example.copy()
            if n%4==1: word[(n*11)%57]^=1<<(n*19%824)
            if n%4==2: word[56]^=(1<<823)|1
            if n%4==3: word=[rng.getrandbits(824 if g==56 else 1023) for g in range(57)]
            good=True;natural=bytearray(K//8)
            for g,cw in enumerate(word):
                a=b=0
                for i in range(824 if g==56 else 1023):
                    if cw>>i&1:
                        a^=alpha[i];b^=alpha[3*i%1023]
                        v=(257*(1023*g+i))%K;natural[v//8]|=1<<(v%8)
                if a or b: good=False
            if good!=(n%4==0): raise ValueError('Independent BCH fixture error')
            expected.write(f'{int(good)}\n')
            for offset in range(0,len(natural),128):
                stimuli.write(f"{int.from_bytes(natural[offset:offset+128],'little'):0256x}\n")


def main(mode):
    name='wp2-qc267-column-probe-'+mode
    files=[RTL,TB,TCL,'vivado/internal-clock.xdc','tools/wp2_qc267_column_probe.py','tools/wp2_qc267_byte_syndromes.py']
    work=stage(name,files);geom=generate(work);files.append(TABLE)
    if mode=='xsim':
        fixture(work)
        run_tool(DEFAULT_BIN,'xvlog',['--sv',RTL,TB],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_column_probe','-s','probe'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['probe','-R'],work,'sim.txt')
        log=(work/'sim.txt').read_text(errors='replace')
        if not re.search('QC267_COLUMN_PROBE_PASS words=40',log): raise ValueError(log[-1700:])
        logs=['compile.txt','elab.txt','sim.txt','probe.hex','expected.mem']
        row=dict(source='Native XSim, exact four-column BCH zero verdict versus independent natural GF sums',words=40,mismatches=0)
    else:
        script=(work/TCL).read_text().replace('rtl/qc267_natural_bch.sv',RTL).replace('-top neon_qc267_natural_bch','-top neon_qc267_column_probe')
        (work/TCL).write_text(script)
        logs=run_synthesis(work,TCL,[])+['native.txt','synthesized.rpt','utilization.rpt','route.rpt','timing.rpt','internal-paths.txt','internal-setup.rpt','internal-hold.rpt','drc.rpt','natural.dcp']
        row=dict(source='Vivado 2019.1 SLR2 four-column sixth-pass BCH probe',resources=utilization(work/'utilization.rpt'),
                 internal_ns=dict(line.split() for line in (work/'internal-paths.txt').read_text().splitlines()))
    publish(name,work,files,logs,{**row,'geometry':geom})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('mode',choices=['xsim','ooc']);main(parser.parse_args().mode)

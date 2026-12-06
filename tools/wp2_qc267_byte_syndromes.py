"""Generate the fixed byte transitions for the 57 streamed BCH(1023,1003) constituents."""
import argparse
from random import Random
import re

from common import ROOT,DEFAULT_BIN,stage,run_tool,run_synthesis
from wp2_hardware import publish
from wp2_qc_batch_impl import utilization


RTL='rtl/qc267_byte_syndromes.sv'
TABLE='rtl/qc267_byte_gf.svh'
TB='sim/tb_qc267_byte_syndromes.sv'


def powers():
    table=[1]
    for _ in range(1022):
        v=table[-1];table.append(((v<<1)&1023)^(9 if v&512 else 0))
    if len(set(table))!=1023: raise ValueError('Unexpected GF(1024) cycle')
    return table


def xor_map(coefficients):
    return '{'+','.join('^'.join(name for name,v in coefficients if v>>bit&1) or "1'b0"
                        for bit in reversed(range(10)))+'}'


def write_gf(work):
    alpha=powers();log={v:i for i,v in enumerate(alpha)}
    def weight(v,p): return alpha[(log[v]+p)%1023]
    lines=[]
    for e in (1,3):
        co=[(f's[{j}]',weight(1<<j,-8*e)) for j in range(10)]
        co += [(f'd[{j}]',alpha[((j-8)*e)%1023]) for j in range(8)]
        lines.extend([f'function automatic [9:0] bch_byte{e}(input [9:0] s,input [7:0] d);',
                      f'    bch_byte{e}={xor_map(co)};endfunction'])
        lines.append(f'function automatic [9:0] bch_middle{e}(input [7:0] d,input [2:0] residue);case(residue)')
        for rr in range(8):
            pos=[(1016+rr+j)%1024 for j in range(8)]
            terms=[(f'd[{j}]',alpha[(v*e)%1023]) for j,v in enumerate(pos) if v!=1023]
            lines.append(f'    {rr}:bch_middle{e}={xor_map(terms)};')
        lines.append('endcase endfunction')
    lines.append('function automatic [39:0] bch_factors(input [5:0] g);case(g)')
    for g in range(57):
        rr=9*g%8
        values=[alpha[(e*p)%1023] for p in (1016+rr,9*g) for e in (1,3)]
        bits=sum(v<<(10*(3-i)) for i,v in enumerate(values))
        lines.append(f"    {g}:bch_factors=40'h{bits:010x};")
    lines.append("    default:bch_factors=0;endcase endfunction")
    lines+=['function automatic [9:0] bch_mul(input [9:0] a,b);reg [18:0] p;begin p=0;',
            '    for(integer j=0;j<10;j=j+1) p=p^(({19{b[j]}} & {9\'d0,a})<<j);',
            '    for(integer j=18;j>=10;j=j-1) begin p[j-7]=p[j-7]^p[j];p[j-10]=p[j-10]^p[j];end',
            '    bch_mul=p[9:0];end endfunction']
    (work/TABLE).write_text('\n'.join(lines)+'\n')


def fixture(work):
    alpha=powers();rng=Random(28570723)
    with (work/'pieces.hex').open('w') as src,(work/'syndromes.hex').open('w') as expected:
        for word in range(35):
            masks=[]
            for g in range(57):
                length=824 if g==56 else 1023
                if word%5==0: x=0
                elif word%5==1: x=1<<rng.randrange(length)
                elif word%5==2: x=(1<<0)|(1<<(length-1))
                else: x=rng.getrandbits(length)
                masks.append(x);a=b=0
                for i in range(length):
                    if x>>i&1: a^=alpha[i];b^=alpha[3*i%1023]
                expected.write(f'{(a<<10)|b:05x}\n')
            for t in range(128):
                lane=sum(((x>>((9*g+8*t+j)%1024))&1)<<(8*g+j) for g,x in enumerate(masks) for j in range(8))
                src.write(f'{lane:0114x}\n')


def main(mode):
    name='wp2-qc267-byte-syndromes-'+mode
    files=[RTL,TB,'tools/wp2_qc267_byte_syndromes.py','vivado/qc267_natural_bch.tcl','vivado/internal-clock.xdc']
    work=stage(name,files);write_gf(work);files.append(TABLE)
    if mode=='xsim':
        fixture(work)
        run_tool(DEFAULT_BIN,'xvlog',['--sv',RTL,TB],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_byte_syndromes','-s','syndromes'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['syndromes','-R'],work,'sim.txt')
        if 'QC267_BYTE_SYNDROMES_PASS constituents=1995' not in (work/'sim.txt').read_text(): raise ValueError((work/'sim.txt').read_text()[-800:])
        logs=['compile.txt','elab.txt','sim.txt','pieces.hex','syndromes.hex']
        record=dict(source='Native XSim, independently calculated natural GF(1024) S1/S3 on all 57 rotated eight-bit lanes',
                    words=35,constituents=1995,syndrome_bits=39900,mismatches=0)
    else:
        tcl='vivado/qc267_natural_bch.tcl'
        script=(work/tcl).read_text().replace('rtl/qc267_natural_bch.sv',RTL).replace('-top neon_qc267_natural_bch','-top neon_qc267_byte_syndromes')
        (work/tcl).write_text(script);logs=run_synthesis(work,tcl,[])+['native.txt','synthesized.rpt','utilization.rpt','route.rpt','timing.rpt','drc.rpt','internal-paths.txt','natural.dcp']
        record=dict(source='Vivado 2019.1 SLR2 routed 57-lane eight-bit BCH syndrome engine with serialized GF output',
                    resources=utilization(work/'utilization.rpt'),internal_ns=dict(line.split() for line in (work/'internal-paths.txt').read_text().splitlines()))
    publish(name,work,files,logs,record)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mode',choices=('xsim','ooc'));main(p.parse_args().mode)

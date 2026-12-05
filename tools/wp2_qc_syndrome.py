"""Check every folded syndrome bit against natural-index scalar parity."""
import argparse
import random
from common import DEFAULT_BIN, ROOT, run_synthesis, run_tool, stage
from wp2_hardware import XDC, publish
from wp2_qc_batch_impl import utilization
from wp2_qc_link_banks import allocation


def vectors(work):
    rows,_=allocation()
    last={col:shift for row in rows for col,shift in row}
    rng=random.Random(0x16529256)
    mask=(1<<256)-1

    def rotate(value,shift):
        return ((value>>shift)|(value<<(256-shift)))&mask

    def parity(word,row):
        value=0
        for col,shift in row:
            value^=rotate(word[col],shift)
        return value

    coded=[rng.getrandbits(256) for _ in range(227)]+[0]*29
    for r,row in enumerate(rows):
        if (227+r,0) not in row: raise ValueError('Parity pivot differs')
        coded[227+r]=parity(coded,row)
    if any(parity(coded,row) for row in rows): raise ValueError('Invalid reference codeword')
    words=[[0]*256,coded,[rng.getrandbits(256) for _ in range(256)]]
    # Cover all natural columns, including the shortened payload boundary and
    # every parity column, using sparse masks spanning the group boundaries.
    for start in range(0,256,8):
        v=coded.copy()
        for j,bit in enumerate((0,1,15,16,127,128,254,255)):
            v[start+j]^=1<<bit
        words.append(v)
    with (work/'groups.hex').open('w',encoding='ascii',newline='\n') as source,(work/'expected.hex').open('w',encoding='ascii',newline='\n') as target:
        source.write(f'{len(words)}\n')
        for word in words:
            raw=[rotate(v,last[c]) for c,v in enumerate(word)]
            checks=[parity(word,row) for row in rows]
            for g in range(31):
                group=sum(((v>>(16*(g%16)))&65535)<<(16*c) for c,v in enumerate(raw))
                source.write(f'{group:01024x}\n')
            for g in range(16):
                group=sum(((v>>(16*g))&65535)<<(16*r) for r,v in enumerate(checks))
                target.write(f'{group:0116x}\n')
    return len(words)


def main(physical):
    name='wp2-qc-scan-syndrome16-'+('synth' if physical else 'xsim')
    rtl='rtl/qc_scan_syndrome16.sv'
    files=[rtl,'rtl/qc_matrix_geometry.svh','results/wp2-qc-base.txt','tools/wp2_qc_syndrome.py']
    tcl='vivado/qc_storage_cut.tcl';bench='sim/tb_qc_scan_syndrome16.sv'
    files+=([tcl,XDC] if physical else [bench]);work=stage(name,files)
    if physical:
        retries=run_synthesis(work,tcl,['scan-syndrome16'])
        publish(name,work,files,['utilization.rpt','hierarchy.rpt','storage.dcp','native.txt',*retries],
                dict(source='Vivado 2019.1 technology synthesis of the folded QC syndrome scanner',
                     checked_bits_per_cycle=464,metrics=utilization(work/'utilization.rpt')))
        return
    words=vectors(work)
    run_tool(DEFAULT_BIN,'xvlog',['--sv',rtl,bench],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc_scan_syndrome16','-s','scan'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['scan','-R'],work,'sim.txt')
    counts=words*7424
    if f'NEON_SCAN_CHECK_PASS words={words} comparisons={counts} groups={words*31}' not in (work/'sim.txt').read_text(errors='replace'):
        raise ValueError('Incomplete native syndrome comparison')
    publish(name,work,files,['groups.hex','expected.hex','compile.txt','elab.txt','sim.txt'],
            dict(source='Native XSim, frozen natural-index graph as an independent scalar oracle',
                 words=words,compared_syndrome_bits=counts,read_groups_per_word=31,mismatches=0))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('xsim','synth'))
    main(parser.parse_args().mode=='synth')

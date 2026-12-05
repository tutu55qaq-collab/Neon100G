"""Exchange 12 short posterior UltraRAMs for the 12 block-RAM banks of the front FIFO."""
from argparse import ArgumentParser
import json
import random
import re

from common import DEFAULT_BIN,ROOT,digest,run_synthesis,run_tool,stage
from ooc import read_metrics
from wp2_hardware import publish
from wp2_qc_recycling_control import literal
from wp2_qc_recycling_paired import NAME,PLAN


FIFO='rtl/llr_rate_fifo.sv'
MACRO='rtl/qc_recycling_wide_ram.sv'
TOP='rtl/qc_cyclic_front.sv'
TB='sim/tb_qc_cyclic_front_ports.sv'


def chosen(layout):
    eligible=[(b['low']+(84 if int(b['high_phases'],16) else 0),i) for i,b in enumerate(layout['ultra'])]
    ids=[i for age,i in sorted(eligible,reverse=True) if age<512][:12]
    if len(ids)!=12: raise ValueError('No room for the additional 12 front banks')
    return sorted(ids)


def design(work,layout,ids):
    lines=['''module neon_qc_cyclic_front(input wire clk,rst,in_valid,input wire [4:0] in_chunks,
       input wire [1791:0] in_data,output wire in_ready,input wire out_ready,output wire out_valid,
       output wire [4:0] out_chunks,output wire [1663:0] out_data,
       input wire enable,input wire [6:0] future_phase,input wire [10:0] future_cursor,
       input wire [863:0] next_values,output wire [863:0] prior_values);
    neon_llr_rate_fifo #(.ROW_BITS(11),.ULTRA_BANKS(28),.PIPE_BANKS(1)) receiver_fifo(clk,rst,in_valid,in_chunks,in_data,in_ready,out_ready,out_valid,out_chunks,out_data);''']
    ages=[]
    for n,i in enumerate(ids):
        bank=layout['ultra'][i];low=bank['low'];mask=int(bank['high_phases'],16)
        ticks=[low+84*((mask>>p)&1) for p in range(84)]
        read=[None]*84
        for p,age in enumerate(ticks): read[(p+age)%84]=int(age!=low)
        if None in read or max(ticks)>=512:raise ValueError('Invalid simple dual-port word')
        ages.append(ticks)
        lines.append(f"    neon_qc_recycling_wide_ram #(.LOW({low}),.LONG_READ({literal(read,1)})) posterior{i}(clk,enable,future_phase,future_cursor,next_values[{72*n}+:72],prior_values[{72*n}+:72]);")
    (work/TOP).write_bytes(('\n'.join(lines)+'\nendmodule\n').encode())
    return ages


def samples(work,ages):
    generator=random.Random(281202048);due=[{} for _ in ages];bits=0
    with (work/'ports.hex').open('w',encoding='ascii',newline='\n') as f:
        for t in range(4096):
            data=generator.getrandbits(864);valid=expected=0
            for i,wave in enumerate(ages):
                when=t+wave[t%84]
                if when in due[i]: raise ValueError('Two writes for one read')
                due[i][when]=(data>>(72*i))%2**72
                if t in due[i]:
                    valid|=1<<i;expected|=due[i].pop(t)<<(72*i);bits+=72
            f.write(f'{data:x} {valid:x} {expected:x}\n')
    return bits


def main(mode):
    name='wp2-qc-recycling-front-'+mode
    files=[FIFO,MACRO,PLAN,'tools/wp2_qc_recycling_front.py']
    tcl='vivado/wp2_unit.tcl';bench='sim/tb_llr_rate_fifo.sv'
    files+=[bench,TB] if mode=='xsim' else [tcl,'vivado/group.xdc']
    work=stage(name,files)
    path=ROOT/'build'/NAME/'layout.json';base=json.loads((work/PLAN).read_bytes())
    if digest(path)!=base['layout_sha256']:raise ValueError('Paired layout differs from the source netlist')
    layout=json.loads(path.read_bytes());ids=chosen(layout);ages=design(work,layout,ids)
    record=dict(source='Vivado 2019.1 28-bank receiver FIFO and the twelve complete 72-bit posterior words',
                selected_posterior_uram_ids=ids,layout_sha256=digest(path),fifo_rows=2048,fifo_dp_symbols=229376,
                complete_receiver_subtotal_bram36=base['with_front_backend_bram36'],
                complete_receiver_subtotal_uram=base['with_front_uram'],
                excludes='remaining posterior banks, first-use LLR distribution, stop/retirement, application port and full timing')
    if mode=='xsim':
        bits=samples(work,ages);glbl=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
        run_tool(DEFAULT_BIN,'xvlog',['--sv',FIFO,MACRO,TOP,bench,TB,str(glbl)],work,'compile.txt')
        for test,alias in [('tb_llr_cyclic_fifo','fifo'),('tb_qc_cyclic_front_ports','posterior')]:
            run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps',test,'glbl','-s',alias],work,'elab-'+alias+'.txt')
            run_tool(DEFAULT_BIN,'xsim',[alias,'-R'],work,'sim-'+alias+'.txt')
        raw=(work/'sim-fifo.txt').read_text(errors='replace')
        row=re.search(r'NEON_LLR_FIFO_PASS (ticks=\d+ .*?write112=\d+)',raw)
        other=(work/'sim-posterior.txt').read_text(errors='replace')
        if not row or f'NEON_CYCLIC_FRONT_PORT_PASS bits={bits}' not in other:
            raise ValueError(raw[-850:]+'\n'+other[-850:])
        record.update(fifo_counters={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',row[1])},
                      checked_posterior_bits=bits,incorrect_posterior_bits=0,fifo_symbol_mismatches=0)
        logs=['compile.txt','elab-fifo.txt','elab-posterior.txt','sim-fifo.txt','sim-posterior.txt','ports.hex']
    else:
        retry=run_synthesis(work,tcl,['neon_qc_cyclic_front'])
        metrics=read_metrics(work)
        if (metrics['uram'],metrics['bram36_equivalent'],metrics['dsp'])!=(28,12,0):
            raise ValueError('Physical memory exchange differs from the allocation')
        record.update(metrics=metrics,register_paths=dict(line.split(' ',1) for line in (work/'internal-paths.txt').read_text().splitlines()))
        logs=['native.txt','utilization.rpt','route.rpt','timing.rpt','internal-paths.txt','drc.rpt','unit.dcp']+retry
    publish(name,work,files+[TOP],logs,record)


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__);cli.add_argument('mode',choices=('xsim','ooc'))
    main(cli.parse_args().mode)

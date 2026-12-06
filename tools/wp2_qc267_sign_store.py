"""Bank the actual last check-node signs and read two complete natural columns."""
import argparse
import json

from common import ROOT, DEFAULT_BIN, stage, run_tool, run_synthesis
from wp2_hardware import publish
from wp2_qc267_geometry import LEAD
from wp2_qc267_natural_bch import TCL, lookup, literal
from wp2_qc267_stream_checks import producers, fixture
from wp2_qc_batch_impl import utilization
from wp2_qc_recycling_awgn import physical_layout,write_geometry


RTL='rtl/qc267_sign_store.sv'
TABLE='rtl/qc267_sign_layout.svh'
TB='sim/tb_qc267_sign_store.sv'
GENERATOR='tools/wp2_qc267_sign_store.py'


def helper_schedule(origins, normal_ready):
    """Schedule one helper write per stripe clock, before its quad is read."""
    rows=[[0]*84 for _ in range(4)]
    first=max(normal_ready[c]-c//4 for c in range(227))
    for stripe in range(4):
        cols=list(range(stripe,256,4))
        for limit in range(first,first+85):
            windows={}
            for c in cols:
                start=origins[c]+84
                end=min(start+83,limit+c//4-1) if c<227 else start+83
                windows[c]=list(range(start,end+1))
            occupied={}
            def place(c,seen):
                for tick in windows[c]:
                    phase=tick%84
                    if phase in seen: continue
                    seen.add(phase)
                    if phase not in occupied or place(occupied[phase][0],seen):
                        occupied[phase]=(c,tick)
                        return True
                return False
            if all(place(c,set()) for c in sorted(cols,key=lambda c:len(windows[c]))): break
        else: raise ValueError('No conflict-free capture for the four quarter-end signs')
        for phase,(c,tick) in occupied.items():
            rows[stripe][phase]=1024+64*(tick//84)+c//4
            if c<227: first=max(first,tick+1-c//4)
    return rows,first


def generate(work,schedule):
    members=producers(schedule);mult=schedule['lift_multiplier']
    origin=[];alignment=[];orient=[];pins=[];normal_ready=[]
    locations=[[[0]*84 for _ in range(14)] for _ in range(4)]
    for col in range(256):
        row,edge,shift,helper=members[col]
        stripe,site=col%4,col//4
        base=LEAD+schedule['starts'][row]+8
        delay=(-site-base-5)%6
        first=base+5+delay
        bank0=((site+first)%84)//6
        origin.append(base);alignment.append(delay)
        orient.append((bank0<<8)|((-mult*shift-schedule['rotations'][row])%256))
        pins.extend(29*u+edge for u in (3*row,3*row+1,3*row+2,helper))
        normal_ready.append(first+6*13+4+1)
        for m in range(14):
            tick=first+6*m
            bank=(bank0+m)%14
            commit=tick+4
            if locations[stripe][bank][commit%84] or (6*bank-tick)%84!=site:
                raise ValueError('Overlapping physical capture')
            locations[stripe][bank][commit%84]=1024+64*(commit//84)+site
    helper_rows,first_quad=helper_schedule(origin,normal_ready)
    lines=[f'localparam MULT={mult}, FIRST_QUAD={first_quad};',*lookup('sign_origin',origin,10),*lookup('sign_alignment',alignment,3),
           *lookup('sign_orientation',orient,12),*lookup('sign_pin_index',pins,12),
           'function automatic integer sign_pin(input integer col,role);sign_pin=sign_pin_index(4*col+role);endfunction',
           'function automatic [10:0] sign_helper(input integer stripe,input [6:0] phase);case(stripe)']
    for stripe,table in enumerate(helper_rows):
        lines.append(f"    {stripe}:begin localparam [923:0] rom={literal(table,11)};sign_helper=rom[11*phase+:11];end")
    lines+=['    default:sign_helper=0;endcase endfunction',
            'function automatic [10:0] sign_location(input integer stripe,b,input [6:0] p);case(14*stripe+b)']
    for stripe,banks in enumerate(locations):
        for bank,table in enumerate(banks):
            lines.append(f'    {14*stripe+bank}:begin localparam [923:0] rom={literal(table,11)};sign_location=rom[11*p+:11];end')
    lines+=['    default:sign_location=0;endcase endfunction']
    (work/TABLE).write_text('\n'.join(lines)+'\n')
    return dict(columns=len(members),word_lanes=3,tickets_per_lane=16,banks_per_stripe=14,
        max_local_alignment=max(alignment),normal_bits_per_column=252,quarter_end_bits=4,
        first_four_column_read=first_quad)


def main(mode):
    name='wp2-qc267-final-sign-store-'+mode
    files=[RTL,TB,TCL,'vivado/internal-clock.xdc',GENERATOR,'tools/wp2_qc267_stream_checks.py',
           'tools/wp2_qc267_natural_bch.py','tools/wp2_qc267_geometry.py','tools/wp2_qc_recycling_awgn.py',
           'tools/wp2_qc_recycling_fabric.py','results/wp2-qc-base.txt','sim/vectors/qc267-superframes.json']
    work=stage(name,files)
    layout=json.loads(physical_layout(True,10,True,24)[0].read_bytes())
    geometry=generate(work,layout['schedule']);files.append(TABLE)
    if mode=='xsim':
        write_geometry(work,layout)
        origin=LEAD+max(layout['schedule']['starts'])+84+8+1
        pins,words,_=fixture(work,layout,origin,terminal=True)
        (work/'pins.hex').write_text(''.join(f'{p:x}\n' for p in pins))
        with (work/'requests.txt').open('w') as requests,(work/'columns.hex').open('w') as expected:
            for n in range(len(words)):
                word=(7*n+5)%len(words)
                for k in range(128):
                    pair=(53*k+17*word)%128
                    requests.write(f'{word} {pair}\n')
                    expected.write(f'{(words[word]>>(512*pair))%2**512:0128x}\n')
        run_tool(DEFAULT_BIN,'xvlog',['--sv',RTL,TB],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','tb_qc267_sign_store','-s','hard'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['hard','-R'],work,'sim.txt')
        log=(work/'sim.txt').read_text(errors='replace')
        if 'QC267_SIGN_STORE_PASS pairs=3072 checked_bits=1572864' not in log: raise ValueError(log[-1500:])
        logs=['compile.txt','elab.txt','sim.txt','pins.hex','columns.hex','requests.txt','geometry.bin']
        record=dict(source='Native XSim from scalar final check-update pins through live tagged BRAM to two natural columns',
            words=24,checked_bits=1572864,natural_bit_mismatches=0)
    else:
        script=(work/TCL).read_text().replace('rtl/qc267_natural_bch.sv',RTL).replace('-top neon_qc267_natural_bch','-top neon_qc267_sign_store').replace('bch_slr2','hard_slr3').replace('X0Y8:CLOCKREGION_X7Y11','X0Y12:CLOCKREGION_X7Y15')
        (work/TCL).write_text(script)
        logs=run_synthesis(work,TCL,[])+['native.txt','synthesized.rpt','utilization.rpt','route.rpt','timing.rpt','drc.rpt','internal-paths.txt','internal-setup.rpt','internal-hold.rpt','natural.dcp']
        record=dict(source='Vivado 2019.1 SLR3 routed last-producer sign capture and natural paired-column readout',
            resources=utilization(work/'utilization.rpt'),internal_ns=dict(line.split() for line in (work/'internal-paths.txt').read_text().splitlines()))
    publish(name,work,files,logs,{**record,'geometry':geometry})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('mode',choices=['xsim','ooc'])
    main(parser.parse_args().mode)

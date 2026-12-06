"""Exercise physical posterior ports with synthesizable internal address generators."""
from argparse import ArgumentParser
import json
from math import gcd
import random

from common import DEFAULT_BIN, ROOT, digest, run_synthesis, run_tool, stage
from ooc import read_metrics
from wp2_hardware import publish
from wp2_qc_recycling_fabric import PLAN, PERIOD, exceptional_ports, graph_paths, main as allocate
from wp2_qc_recycling_ports import recycle


RTL = ['rtl/qc_recycling_ram.sv','rtl/qc_recycling_address.sv']
GENERATED = 'rtl/qc_recycling_control.sv'


def literal(values,width):
    packed=sum((v%2**width)<<(width*i) for i,v in enumerate(values))
    return f"{len(values)*width}'h{packed:x}"


def address_instance(index,width,base,profile,array_rom=False):
    _,rows=recycle(profile)
    if array_rom in (4,5):
        lo=min(profile);stride=gcd(PERIOD,lo)
        if all(x in (lo,lo+PERIOD) for x in profile):
            pos=[];neg=[];lower=[];upper=[]
            for p,(region,epoch,n) in enumerate(rows):
                q=(p+stride)%PERIOD
                other,next_epoch,depth=rows[q]
                if other!=region or depth!=n or (p<stride and epoch!=0):
                    raise ValueError('Invalid regular address orbit')
                step=((p+stride)//PERIOD+epoch-next_epoch)%n
                pos.append(step);neg.append(step-n)
                lower.append(base+region);upper.append(base+region+n)
            if array_rom==5:
                pairs=list(dict.fromkeys(zip(pos,neg)))
                if len(pairs)>4 or any((lower[p],upper[p])!=(lower[p%stride],upper[p%stride]) for p in range(PERIOD)):
                    raise ValueError('Unsupported joint address orbit')
                codes=[pairs.index(pair) for pair in zip(pos,neg)]
                options=pairs+[pairs[0]]*(4-len(pairs))
                increments=[value for positive,negative in options for value in (negative,positive)]
                params=dict(W=width,G=stride,PHASE_CODES=literal(codes,2),INCREMENTS=literal(increments,width+1),
                            LOWER=literal(lower[:stride],width),UPPER=literal(upper[:stride],width))
                module='neon_qc267_joint_orbit'
            else:
                params=dict(W=width,G=stride,POS=literal(pos,width+1),NEG=literal(neg,width+1),
                            BASE=literal(lower,width),ENDPOINT=literal(upper,width))
                module='neon_qc_orbit_step'
            args=',\n        '.join(f'.{k}({v})' for k,v in params.items())
            return f'    wire [{width-1}:0] a{index};\n    {module} #(\n        {args}) address{index}(clk,rst,advance,phase,a{index});'
        array_rom=2
    periods=sorted({n for _,_,n in rows})
    select=max(1,(len(periods)-1).bit_length())
    plus=[];wrap=[];limits=[];which=[]
    for region,phase_offset,n in rows:
        bias=(-phase_offset)%n
        which.append(periods.index(n))
        plus.append(base+region+bias)
        wrap.append(base+region+bias-n)
        limits.append(n-bias)
    options=dict(W=width,K=len(periods),SEL=select,ARRAY_ROM=int(array_rom),PERIODS=literal(periods,12),WHICH=literal(which,select),
                 PLUS=literal(plus,width),WRAP=literal(wrap,width),LIMITS=literal(limits,width+1))
    parameters=',\n        '.join(f'.{k}({v})' for k,v in options.items())
    return f'    wire [{width-1}:0] a{index};\n    neon_qc_recycling_address #(\n        {parameters}) address{index}(clk,rst,advance,phase,a{index});'


def design(work,array_rom=False):
    ledger=json.loads((ROOT/PLAN).read_bytes())
    layout_file=ROOT/'build/wp2-qc-recycling-fabric/layout.json'
    if digest(layout_file)!=ledger['layout_sha256']: raise ValueError('Stale physical layout')
    layout=json.loads(layout_file.read_bytes())
    fields,spill=graph_paths()
    extra,_=exceptional_ports(spill)
    profiles=[f['lag'] for f in fields]+extra
    blocks=layout['blocks']
    shallow=next(b for b in blocks if b['primitive']=='RAMB18E2' and len(b['ports'])==2 and
                 any(i>=len(fields) for i,_,_ in b['ports']))
    deep=next(b for b in blocks if b['primitive']=='RAMB36E2' and len(b['ports'])==2)
    ultra=next(b for b in layout['ultra'] if len(b['fields'])==4 and int(b['high_phases'],16)!=0)
    mask=int(ultra['high_phases'],16);low=ultra['low']
    age=[low+PERIOD*((mask>>i)&1) for i in range(PERIOD)]
    read_high=[0]*PERIOD
    for p,dt in enumerate(age): read_high[(p+dt)%PERIOD]=int(dt>low)
    ports=shallow['ports']+deep['ports']
    instances='\n'.join(address_instance(j,10 if j<2 else 11,base,profiles[i],array_rom) for j,(i,base,_) in enumerate(ports))
    source=f"""// Generated from the frozen physical port assignment by wp2_qc_recycling_control.py.
module neon_qc_recycling_control(input wire clk,rst,advance,input wire [143:0] data,output reg [143:0] prior);
    reg [6:0] phase;reg [10:0] cursor;
    reg [2:0] valid;reg [143:0] d0,d1,d2;wire [143:0] raw;
    always @(posedge clk) begin
        if(rst) begin phase<=0;cursor<=0;valid<=0;end
        else if(advance) begin
            phase<=phase==83?0:phase+1'b1;cursor<=cursor+1'b1;valid<={{valid[1:0],1'b1}};
            d0<=data;d1<=d0;d2<=d1;prior<=raw;
        end
    end
    wire run=advance && !rst && valid[2];
{instances}
    neon_qc_recycling_ram small_bank(clk,run,a0,a1,d2[17:0],d2[35:18],raw[17:0],raw[35:18]);
    neon_qc_recycling_deep deep_bank(clk,run,a2,a3,d2[53:36],d2[71:54],raw[53:36],raw[71:54]);
    localparam [83:0] HIGH={literal(read_high,1)};
    reg [10:0] w0,w1,w2,r0,r1,r2,offset;
    always @(posedge clk) if(advance) begin
        w0<=cursor;w1<=w0;w2<=w1;offset<=HIGH[phase]?11'd{low+PERIOD}:11'd{low};
        r0<=cursor;r1<=r0-offset;r2<=r1;
    end
    URAM288_BASE ultra_bank(.CLK(clk),.SLEEP(1'b0),
        .ADDR_A({{12'd0,w2}}),.EN_A(run),.RDB_WR_A(1'b1),.DIN_A(d2[143:72]),.BWE_A(9'h1ff),.RST_A(1'b0),
        .ADDR_B({{12'd0,r2}}),.EN_B(run),.RDB_WR_B(1'b0),.DIN_B(72'd0),.BWE_B(9'd0),.RST_B(1'b0),.DOUT_B(raw[143:72]),
        .OREG_CE_A(1'b1),.OREG_CE_B(1'b1),.OREG_ECC_CE_A(1'b1),.OREG_ECC_CE_B(1'b1),
        .INJECT_SBITERR_A(1'b0),.INJECT_DBITERR_A(1'b0),.INJECT_SBITERR_B(1'b0),.INJECT_DBITERR_B(1'b0));
endmodule
"""
    (work/GENERATED).write_bytes(source.encode())
    return [profiles[i] for i,_,_ in ports]+[age]*4,dict(bram18=shallow['ports'],bram36=deep['ports'],uram=ultra)


def fixture(work,profiles):
    rng=random.Random(26784)
    due=[{} for _ in profiles]
    tick=reads=pauses=resets=0
    with (work/'control.hex').open('w',encoding='ascii',newline='\n') as file:
        for clock in range(10752):
            reset=clock in (0,4810)
            advance=not reset and rng.randrange(20)!=0
            data=rng.getrandbits(144)
            valid=expected=0
            if reset:
                resets+=1
                tick=0
                due=[{} for _ in profiles]
            elif advance:
                for j,profile in enumerate(profiles):
                    # The producer-to-consumer oracle needs no RAM address.
                    target=tick+profile[tick%PERIOD]+4
                    if target in due[j]: raise ValueError('Multiple producers for one read')
                    due[j][target]=data>>(18*j)&0x3ffff
                    if tick in due[j]:
                        valid|=1<<j
                        expected|=due[j].pop(tick)<<(18*j)
                        reads+=1
                tick+=1
            else: pauses+=1
            file.write(f'{int(reset)} {int(advance)} {data:x} {valid:x} {expected:x}\n')
    return reads,pauses,resets


def main(mode,array_rom):
    allocate()
    name='wp2-qc-recycling-control-'+{0:'',1:'array-',2:'logic-',3:'cursor-',4:'step-'}[array_rom]+mode
    tb='sim/tb_qc_recycling_control.sv'
    tcl='vivado/wp2_unit.tcl'
    files=RTL+[PLAN,'tools/wp2_qc_recycling_control.py','tools/wp2_qc_recycling_fabric.py','tools/wp2_qc_recycling_ports.py',
        'tools/wp2_qc_link_banks.py','tools/wp2_qc_segmented_ports.py','results/wp2-qc-base.txt']
    files += [tb] if mode=='xsim' else [tcl,'vivado/group.xdc']
    work=stage(name,files)
    profiles,units=design(work,array_rom)
    files=files+[GENERATED]
    record=dict(source='Vivado 2019.1 physical RAMs and internal phase/epoch/address control on eight 18-bit posterior streams',
                allocated_ports=units,descriptor_mapping={0:'packed',1:'inferred word ROM',2:'explicit logic, orbit endpoints',3:'per-phase cursor metadata, lazy reset',4:'signed incremental orbit cursors with explicit irregular-port fallback'}[array_rom],application_port_measured=False,
                excludes='remaining RAMs, producer and consumer adapters, check logic and frame handling')
    if mode=='xsim':
        reads,pauses,resets=fixture(work,profiles)
        glbl=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
        run_tool(DEFAULT_BIN,'xvlog',['--sv',*RTL,GENERATED,tb,str(glbl)],work,'compile.txt')
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','-L','unisims_ver','--timescale','1ns/1ps','tb_qc_recycling_control','glbl','-s','control'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['control','-R'],work,'sim.txt')
        marker=f'NEON_RECYCLE_CONTROL_PASS clocks=10752 reads={reads} pauses={pauses} resets={resets}'
        if marker not in (work/'sim.txt').read_text(errors='replace'): raise ValueError((work/'sim.txt').read_text(errors='replace')[-1000:])
        record.update(checked_bits=reads*18,clocks=10752,advance_pauses=pauses,resets=resets,incorrect_bits=0)
        logs=['compile.txt','elab.txt','sim.txt','control.hex']
    else:
        retries=run_synthesis(work,tcl,['neon_qc_recycling_control'])
        paths=dict(s.split(' ',1) for s in (work/'internal-paths.txt').read_text().splitlines())
        record.update(metrics=read_metrics(work),register_paths=paths,clock_ns=3.2)
        logs=['native.txt','unit.dcp','timing.rpt','route.rpt','utilization.rpt','drc.rpt','internal-paths.txt']+retries
    publish(name,work,files,logs,record)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('xsim','ooc'))
    parser.add_argument('--array-rom',action='store_true',help='select each precomputed descriptor by its seven-bit word address')
    parser.add_argument('--logic-rom',action='store_true',help='keep the phase descriptors in logic and share constant orbit endpoints')
    parser.add_argument('--cursor',action='store_true',help='store the 84 live address counters locally in distributed RAM')
    parser.add_argument('--step',action='store_true',help='advance regular address orbits by their exact signed phase increments')
    args=parser.parse_args()
    if sum((args.array_rom,args.logic_rom,args.cursor,args.step))>1: parser.error('choose one descriptor mapping')
    main(args.mode,4 if args.step else 3 if args.cursor else 2 if args.logic_rom else int(args.array_rom))

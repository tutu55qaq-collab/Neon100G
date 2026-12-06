"""Compare every regular port of the original and compact native address circuitry."""
import argparse
from pathlib import Path
import re
import shutil

from common import DEFAULT_BIN, digest, run_tool, stage
from wp2_hardware import publish


TOP='rtl/qc_recycling_inner.sv'
RTL=['rtl/qc_recycling_address.sv','rtl/qc267_joint_orbit.sv']
REGULAR=r'    wire \[(\d+):0\] a(\d+);\s+(neon_qc(?:267_joint_orbit|_orbit_step) #\([\s\S]*?\)) address\2\(clk,rst,advance,phase,a\2\);'


def ports(source):
    return {int(i):(int(w)+1,body) for w,i,body in re.findall(REGULAR,source)}


def main(old,new):
    name='wp2-qc267-joint-orbit-xsim'
    files=[*RTL,'tools/wp2_qc267_orbit_equivalence.py']
    work=stage(name,files)
    if digest(old/RTL[0])!=digest(work/RTL[0]) or digest(new/RTL[1])!=digest(work/RTL[1]):
        raise ValueError('Different native address implementation')
    inventory=[]
    for snapshot,label in ((old,'original'),(new,'joint')):
        copy='rtl/'+label+'-parent.sv'
        shutil.copyfile(snapshot/TOP,work/copy)
        files.append(copy)
        inventory.append(ports((work/copy).read_text()))
    baseline,compact=inventory
    if len(baseline)!=1024 or baseline.keys()!=compact.keys():
        raise ValueError('Changed regular physical port assignment')
    bench=['''`timescale 1ns/1ps
module tb;
    reg clk=0, rst=1, advance=0;
    always #1.6 clk=!clk;
    reg [6:0] phase=0;
    reg [31:0] lfsr=32'h267529;
    integer clock_count, steps=0, checked=0, warm=0;
    always @(posedge clk) begin
        if(rst) begin phase<=0;warm<=0;end
        else if(advance) begin phase<=phase==83 ? 0 : phase+1'b1;if(warm!=3) warm<=warm+1;end
    end''']
    for i,(width,old_body) in baseline.items():
        new_width,new_body=compact[i]
        if new_width!=width or 'neon_qc267_joint_orbit' not in new_body: raise ValueError('Incompatible port '+str(i))
        bench.append(f'''    wire [{width-1}:0] o{i},n{i};
    {old_body} before_{i}(clk,rst,advance,phase,o{i});
    {new_body} after_{i}(clk,rst,advance,phase,n{i});
    always @(negedge clk) if(warm==3 && ((^o{i})===1'bx || o{i}!==n{i}))
        $fatal(1,"address mismatch port={i} cycle=%0d phase=%0d old=%0d new=%0d",clock_count,phase,o{i},n{i});''')
    bench.append('''    initial begin
        repeat(3) @(negedge clk);
        for(clock_count=0;clock_count<100800;clock_count=clock_count+1) begin
            rst=(clock_count==0 || clock_count==2879);
            advance=lfsr[2:0]!=0;
            lfsr={lfsr[30:0],lfsr[31]^lfsr[21]^lfsr[1]^lfsr[0]};
            if(advance && !rst) steps+=1;
            if(warm==3) checked+=1;
            @(negedge clk);
        end
        $display("QC267_ORBITS_PASS cycles=%0d steps=%0d checked=%0d",clock_count,steps,checked);
        $finish;
    end
endmodule''')
    tb='rtl/tb_address_equivalence.sv'
    (work/tb).write_text('\n'.join(bench)+'\n')
    glbl=DEFAULT_BIN.parent/'data/verilog/src/glbl.v'
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*RTL,tb,str(glbl)],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','-L','unisims_ver','tb','glbl','-s','orbit'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['orbit','-R'],work,'sim.txt')
    mark=re.search(r'QC267_ORBITS_PASS cycles=(\d+) steps=(\d+) checked=(\d+)',(work/'sim.txt').read_text())
    if not mark: raise ValueError((work/'sim.txt').read_text()[-1200:])
    clocks,advanced,checked=map(int,mark.groups())
    publish(name,work,[*files,tb],['compile.txt','elab.txt','sim.txt'],
            dict(source='Native XSim of both address generators at every original regular posterior port',
                 ports=len(baseline),clocks=clocks,advanced=advanced,stalls=clocks-advanced-2,
                 checked_addresses=checked*len(baseline),mismatches=0,midstream_resets=1))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original',type=Path)
    parser.add_argument('joint',type=Path)
    args=parser.parse_args()
    main(args.original,args.joint)

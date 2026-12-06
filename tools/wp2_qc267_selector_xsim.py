"""Verify every original 57-way BCH bit source after native physical partitioning."""
import argparse
from pathlib import Path
import shutil
from common import DEFAULT_BIN,digest,run_tool,stage
from wp2_hardware import publish


def main(partition):
    name='wp2-qc267-terminal-selector-xsim'
    files=['tools/wp2_qc267_selector_xsim.py']
    work=stage(name,files)
    sources=['rtl/qc267_verdict.sv','rtl/terminal_verdict.sv']
    for src in sources:
        (work/src).parent.mkdir(exist_ok=True)
        shutil.copyfile(partition/src,work/src)
    baseline=(work/sources[0]).read_text()
    original='wire [1022:0] group_bits=interleaved[1023*scan_group+:1023];'
    if baseline.count(original)!=1: raise ValueError('Changed unpacked reference')
    lowered=(work/sources[1]).read_text()
    start=lowered.index('wire [1022:0] group_bits;')
    stop=lowered.index('        assign scan_hard',start)
    body=lowered[start:stop]
    bench='selector.sv'
    (work/bench).write_text('''`timescale 1ns/1ps
module tb_selector;
    reg [58310:0] interleaved;
    reg [5:0] scan_group;
    '''+original.replace('group_bits','reference_bits')+'\n'+body+'''
    initial begin
        for(integer pattern=0;pattern<34;pattern=pattern+1) begin
            for(integer k=0;k<58311;k=k+1)
                interleaved[k]=pattern<32 ? ((k>>(pattern%16))&1)^(pattern>=16) : pattern==33;
            for(integer g=0;g<64;g=g+1) begin
                scan_group=g;#1;
                if(group_bits!==reference_bits) $fatal(1,"wrong BCH slice group=%d pattern=%d",g,pattern);
            end
        end
        $display("QC267_SELECTOR_PASS selectors=64 bits=1023 patterns=34");$finish;
    end
endmodule
''')
    run_tool(DEFAULT_BIN,'xvlog',['--sv',bench],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['tb_selector','-s','selector'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['selector','-R'],work,'sim.txt')
    if 'QC267_SELECTOR_PASS selectors=64 bits=1023 patterns=34' not in (work/'sim.txt').read_text():
        raise ValueError((work/'sim.txt').read_text()[-1000:])
    publish(name,work,files+sources+[bench],['compile.txt','elab.txt','sim.txt'],
            dict(source='Native XSim comparison of the actual frozen variable part-select and the physical 32-bit slices',
                 original_sha256=digest(work/sources[0]),lowered_sha256=digest(work/sources[1]),
                 six_bit_selector_values=64,outputs_per_address=1023,bit_index_patterns=34,
                 matched_including_out_of_range_unknowns=True))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('partition',type=Path)
    main(p.parse_args().partition)

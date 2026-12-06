"""Run the seven physical stripe arbiters with the column permutation and all 28 receiver banks."""
from argparse import ArgumentParser
from array import array
import json
import shutil

from common import DEFAULT_BIN,ROOT,digest,run_synthesis,run_tool,stage
from ooc import read_metrics
from wp2_hardware import publish
from wp2_qc_channel_heads import descriptors,simulate
from wp2_qc_channel_reads import check_vectors,geometry,inputs,received_chunks


RTL=['rtl/llr_rate_fifo.sv','rtl/qc_column_reorder.sv','rtl/qc_cyclic_channel.sv','rtl/qc_channel_reader.sv']
CUT,WINDOW=160,150
HEADER='rtl/qc_channel_program.svh'
MEMORY='channel-program.mem'


def program(work):
    first,_=geometry(True)
    stripes=[min(first[i:i+4]) for i in range(0,len(first),4)]
    programs=descriptors(stripes,CUT,7)
    starts={key:[] for key in ('first_prefix','prefix_pointer','first_tail','first_tail_clock','tail_pointer')}
    words=[]
    for pre,tail in programs:
        if not pre or not tail: raise ValueError('Empty cyclic reader partition')
        for kind,sequence in (('prefix',pre),('tail',tail)):
            start=len(words)
            for n,i in enumerate(sequence):
                descriptor=((n+1==len(sequence))<<19)|(stripes[i]<<8)|(i//7)
                words.append(descriptor)
            starts['first_'+kind].append(words[start])
            starts[kind+'_pointer'].append(start+1)
            if kind=='tail': starts['first_tail_clock'].append(stripes[sequence[0]])
    if len(words)!=1024: raise ValueError('Each natural stripe requires exactly one descriptor')
    text=[]
    for name,values in starts.items():
        bits=11 if name.endswith('clock') else 10 if name.endswith('pointer') else 20
        text.append(f'function automatic [{bits-1}:0] {name}(input [2:0] r);\n    case(r)')
        text.extend(f"        3'd{i}: {name}={bits}'d{v};" for i,v in enumerate(values))
        text.append(f"        default: {name}=0;\n    endcase\nendfunction")
    (work/HEADER).write_bytes(('\n'.join(text)+'\n').encode())
    (work/MEMORY).write_bytes(('\n'.join(f'{v:05x}' for v in words)+'\n').encode())


def main(mode,forced,admitted=False):
    name='wp2-qc-recycling-reader-'+('admitted-' if admitted else '')+(('forced-' if forced else 'adaptive-') if mode=='xsim' else '')+mode
    sources=RTL+['tools/wp2_qc_channel_reader.py','tools/wp2_qc_channel_reads.py','tools/wp2_qc_channel_heads.py',
                 'results/wp2-qc-recycling-paired-awgn.json']
    logic=RTL.copy()
    if admitted:
        logic+=['rtl/qc_cyclic_admission.sv','rtl/qc_rx_admission.sv']
        sources+=logic[len(RTL):]
    tb='sim/tb_qc_channel_reader.sv';tcl='vivado/wp2_unit.tcl'
    if mode=='xsim':
        observation=simulate(forced,CUT,WINDOW,1200,True,0,16,4,True)
        if observation['late_chunks'] or observation['overwritten']: raise ValueError(observation)
        plan='wp2-qc-recycling-channel-heads-'+('forced' if forced else 'adaptive')
        sources += [tb,'results/'+plan+'.json']
    else: sources += [tcl,'vivado/group.xdc']
    work=stage(name,sources);program(work)
    if mode=='ooc':
        retries=run_synthesis(work,tcl,['neon_qc_channel_reader'])
        metrics=read_metrics(work)
        rec=dict(source='Vivado 2019.1 SLR3 implementation of seven on-chip arbiters and the physical permuted input ring',
                 expected_memories_and_dsp=(metrics['uram'],metrics['bram36_equivalent'],metrics['dsp'])==(28,0,0),
                 metrics=metrics,register_paths=dict(s.split(' ',1) for s in (work/'internal-paths.txt').read_text().splitlines()))
        logs=['native.txt','utilization.rpt','route.rpt','timing.rpt','unit.dcp','drc.rpt','internal-paths.txt']+retries
    else:
        starts,_,controls,raw=inputs(forced);shutil.copyfile(raw,work/'ingress.txt')
        path=ROOT/'build'/plan/'reads.bin'
        if digest(path)!=observation['requests_sha256']: raise ValueError('Changed expected stripe requests')
        reads=array('i')
        with path.open('rb') as f: reads.fromfile(f,observation['read_requests'])
        receipt=json.loads((work/'results/wp2-qc-recycling-paired-awgn.json').read_bytes())
        words=received_chunks(True,receipt['fixture_sha256'])
        length=check_vectors(work,reads,words,starts)
        if admitted:
            visits=ROOT/'build'/('wp2-qc-recycling-admission-'+('forced-' if forced else 'adaptive-')+'xsim')/'visits.txt'
            if digest(visits)!=controls['evidence_sha256']['visits.txt']: raise ValueError('Changed observed control trace')
            with (work/'syndromes.hex').open('w',encoding='ascii',newline='\n') as dst:
                for line in visits.read_text().splitlines():
                    fields=line.split()
                    dst.write(f"{int(forced)} {fields[10]} {fields[11]}\n")
        run_tool(DEFAULT_BIN,'xvlog',['--sv','-i','rtl',*logic,tb],work,'compile.txt')
        bench='tb_qc_admitted_reader' if admitted else 'tb_qc_channel_reader'
        run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps',bench,'-s','reader'],work,'elab.txt')
        run_tool(DEFAULT_BIN,'xsim',['reader','-R'],work,'sim.txt')
        result=(work/'sim.txt').read_text(errors='replace')
        if f'NEON_CHANNEL_READER_PASS clocks={length} chunks=1044480 returned_words=255' not in result:
            raise ValueError(result[-1600:])
        rec=dict(observation,source='Vivado 2019.1 native autonomous soft-input memory reader with actual word-start grants replayed from the receiver admission run',
                 checked_received_llrs=16*len(reads),application_port_measured=False,physical_address_or_tag_errors=0,
                 incorrect_soft_samples=0,input_backpressure=0,physical_collisions=0,ordered_word_releases=255,
                 receiver_oracle_sha256=receipt['fixture_sha256']['channel.bin'])
        logs=['compile.txt','elab.txt','sim.txt','requests.hex','ingress.txt']
        if admitted:
            rec.update(source='Vivado 2019.1 native raw receive counting, word admission, independent feedback ownership, autonomous addressing and actual returned soft values',
                       externally_supplied_grants=False,syndrome_flags_from_observed_receiver=True)
            logs+=['syndromes.hex']
    rec.update(independent_arbiters=7,hard_input_banks=28,descriptor_bits_per_bank_group=20480,
        excludes='local staging and delivery to the arithmetic pins, stop feedback, BCH/CRC and business throughput')
    publish(name,work,sources+[HEADER],logs+[MEMORY],rec)


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__);cli.add_argument('mode',choices=('xsim','ooc'));cli.add_argument('--forced',action='store_true')
    cli.add_argument('--admitted',action='store_true',help='generate word start grants from actual raw input and the observed stop flags')
    args=cli.parse_args()
    if args.mode=='ooc' and args.admitted: cli.error('select the admitted receiver simulation or the physical reader OOC')
    main(args.mode,args.forced,args.admitted)

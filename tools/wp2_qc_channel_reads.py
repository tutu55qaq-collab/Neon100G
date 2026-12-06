"""Schedule one physical first-use read per received 64-bit chunk on the 28 ingress banks."""
from argparse import ArgumentParser
from array import array
from bisect import bisect_left
from collections import Counter
from heapq import heappop,heappush
import json
from pathlib import Path
import shutil
import struct

from common import DEFAULT_BIN,ROOT,digest,run_synthesis,run_tool,stage,write_plan
from ooc import read_metrics
from wp2_hardware import publish
from wp2_qc_cyclic_admission import BASE


BANKS,ROWS,CHUNKS,PIPE=28,2048,4096,3


def geometry(reordered=False,epochs=None):
    name=f'wp2-qc-recycling-layer{epochs}-awgn' if epochs else 'wp2-qc-recycling-paired-awgn'
    lift=237 if not epochs else json.loads((ROOT/'results/wp2-qc-recycling-layer-permuted-search.json').read_bytes())['lift_multiplier']
    record=json.loads((ROOT/'results'/(name+'.json')).read_bytes())
    path=ROOT/'build'/name/'geometry.bin'
    if digest(path)!=record['geometry_sha256']: raise ValueError('Changed receiver geometry')
    with path.open('rb') as f:
        _,ports=struct.unpack('<ii',f.read(8));f.seek(4*ports*(1+3*84),1)
        clocks=array('i');clocks.fromfile(f,7424*2)
        pins=array('i');pins.fromfile(f,7424*29*7)
    use=[-1]*65536
    for c in range(7424):
        for e in range(29):
            k=7*(29*c+e)
            if pins[k]>=0 and pins[k+5]:
                v=pins[k]
                if reordered: v=(v&~255)+((lift*v)&255)
                if use[v]>=0: raise ValueError('Repeated channel variable')
                use[v]=clocks[2*c]
    if min(use)<0: raise ValueError('Missing initial receive sample')
    return [min(use[i:i+16]) for i in range(0,len(use),16)],[max(use[i:i+16]) for i in range(0,len(use),16)]


def column_write_times(natural):
    # Assemble each complete 256-LLR column, permute its fixed wires, then
    # serialize up to 28 chunks. Two full columns can arrive on one clock.
    counts=Counter(natural);partial=pending=0;out=array('i')
    for t in range(1,natural[-1]+3):
        columns,partial=divmod(partial+counts.get(t,0),16)
        pending+=16*columns
        sent=min(BANKS,pending);pending-=sent
        if pending>12:raise ValueError('Output spill exceeds three four-chunk beats')
        out.extend([t+4]*sent)
    if partial or pending or len(out)!=len(natural):raise ValueError('Incomplete received column')
    return out


def inputs(forced,single=False,epochs=None):
    name='wp2-qc-recycling-admission-'+(f'layer{epochs}-' if epochs else '')+('single-' if single else '')+('forced-' if forced else 'adaptive-')+'xsim'
    admission=json.loads((ROOT/'results'/(name+'.json')).read_bytes())
    schedule=ROOT/'build'/name/'visits.txt'
    raw=ROOT/'build'/BASE/'ingress.txt'
    if digest(schedule)!=admission['evidence_sha256'][schedule.name] or digest(raw)!=admission['source_cadence_sha256']:
        raise ValueError('Changed checked admission or receiver trace')
    starts=[]
    for g,line in enumerate(schedule.open(encoding='ascii')):
        fields=line.split();first=int(fields[5],16);ids=int(fields[6],16)
        for j in range(3):
            if first&(1<<j):
                if (ids>>(16*j))&65535!=len(starts): raise ValueError('Wrong admission order')
                starts.append(g*84)
    writes=array('i')
    for n,line in enumerate(raw.open(encoding='ascii'),1):
        writes.extend([n]*int(line.partition(' ')[0]))
    if len(starts)!=255 or len(writes)!=255*CHUNKS: raise ValueError('Incomplete superframe')
    return starts,writes,admission,raw


def schedule_reads(starts,writes,first,last,prefix,lookahead):
    # Sources for a pre-admission read are already received and the word
    # has reached the first three positions of the pending queue. Its priority
    # uses only bits already accepted and the maximum 28 chunks per clock.
    # Other chunks become eligible only when the actual start grant arrives.
    reads=array('i',[-1])*len(writes);late_reads=late_clocks=overwrites=0
    max_clock=starts[-1]+max(last)+2*84
    occupancy=array('i',[0])*(max_clock+PIPE+2)
    first_word=array('i',[max_clock])*len(starts)
    final_read=array('i',[0])*len(starts)
    for bank in range(BANKS):
        jobs=[]
        for chunk in range(bank,len(writes),BANKS):
            word,index=divmod(chunk,CHUNKS)
            wr=writes[chunk];start=starts[word]
            if first[index]<prefix:
                # Earliest possible full word, before any as-yet-unseen pilots.
                earliest=wr+(CHUNKS-index-1+BANKS-1)//BANKS
                due=earliest+first[index]-PIPE
                allowed=starts[word-3] if word>=3 else 0
            else:
                due=start+first[index]-PIPE;allowed=start
            jobs.append((max(wr+1,allowed,due-lookahead),due,chunk))
        jobs.sort();heap=[];n=0;t=0
        while n<len(jobs) or heap:
            if not heap: t=max(t,jobs[n][0])
            while n<len(jobs) and jobs[n][0]<=t:
                _,deadline,chunk=jobs[n];heappush(heap,(deadline,chunk));n+=1
            _,chunk=heappop(heap);word,index=divmod(chunk,CHUNKS)
            reads[chunk]=t
            returned=t+PIPE;due=starts[word]+first[index]
            if returned>due: late_reads+=1;late_clocks=max(late_clocks,returned-due)
            if chunk+BANKS*ROWS<len(writes) and t>=writes[chunk+BANKS*ROWS]: overwrites+=1
            first_word[word]=min(first_word[word],returned);final_read[word]=max(final_read[word],t)
            # Reserve the whole chunk through its final individual LLR use.
            occupancy[returned]+=1;occupancy[max(returned,starts[word]+last[index])+1]-=1
            t+=1
    peak=used=0
    for change in occupancy:
        used+=change;peak=max(peak,used)
    if used or min(reads)<0: raise ValueError('Unbalanced initial-channel retirement')
    oldest=0;retain_peak=0
    for word,clock in enumerate(final_read):
        oldest=max(oldest,clock+1)
        retain_peak=max(retain_peak,bisect_left(writes,oldest+1)-word*CHUNKS)
    return dict(causal_priority=True,hardware_read_pipeline_clocks=PIPE,words=len(starts),
                raw_chunks_read_once=len(reads),late_chunks=late_reads,maximum_lateness_clocks=late_clocks,
                overwritten_before_read=overwrites,peak_retained_input_chunks=retain_peak,physical_input_chunks=BANKS*ROWS,
                staging_peak_chunks=peak,staging_peak_payload_bits=64*peak,
                maximum_first_prefetch_lead_clocks=max(s-t for s,t in zip(starts,first_word)),
                prefix_window_clocks=prefix,ready_lookahead_clocks=lookahead),reads


def received_chunks(reordered,witness,lift=237):
    oracle=ROOT/'build/wp2-qc-strict7-sixbit-vectors/channel.bin'
    if digest(oracle)!=witness['channel.bin']: raise ValueError('Changed receiver LLR oracle')
    soft=oracle.read_bytes()
    if reordered:
        shuffled=bytearray(len(soft))
        for z in range(256):
            shuffled[(lift*z)%256::256]=soft[z::256]
        soft=shuffled
    reference=bytes((a&15)|((b&15)<<4) for a,b in zip(soft[::2],soft[1::2]))
    return memoryview(reference).cast('Q')


def check_vectors(work,reads,words,starts=None):
    if len(words)<len(reads): raise ValueError('Insufficient independently generated LLR values')
    length=max(reads)+PIPE+(24 if starts is not None else 3)
    grants=Counter(starts or ())
    table=array('i',[-1])*(length*BANKS)
    ends=[0]*255
    for chunk,t in enumerate(reads):
        index=BANKS*t+chunk%BANKS
        if table[index]>=0: raise ValueError('Simultaneous requests to one physical read port')
        table[index]=chunk;ends[chunk//CHUNKS]=max(ends[chunk//CHUNKS],t)
    release=Counter();end=0
    for t in ends:
        end=max(end,t+1)
        while release[end]>=14: end+=1
        release[end]+=1
    with (work/'requests.hex').open('w',encoding='ascii',newline='\n') as f:
        for t in range(length):
            mask=rows=data=tags=indices=0
            for b,chunk in enumerate(table[BANKS*t:BANKS*(t+1)]):
                if chunk>=0:
                    mask|=1<<b;rows|=(chunk//BANKS%ROWS)<<(11*b);data|=words[chunk]<<(64*b)
                    if starts is not None and b%4==0:
                        word,index=divmod(chunk,CHUNKS)
                        tags|=word<<(16*(b//4));indices|=(index//4)<<(10*(b//4))
            if starts is None: f.write(f'{mask:x} {rows:x} {data:x} {release[t]:x}\n')
            else: f.write(f'{grants[t]:x} {mask:x} {rows:x} {data:x} {tags:x} {indices:x}\n')
    return length


def native(name,plan_name,reads,raw,record):
    if record['late_chunks'] or record['overwritten_before_read']:
        raise ValueError('First-use schedule missed data before connecting the native input ring')
    rtl=['rtl/llr_rate_fifo.sv','rtl/qc_cyclic_channel.sv','rtl/qc_column_reorder.sv','sim/tb_qc_cyclic_channel.sv']
    files=rtl+['tools/wp2_qc_channel_reads.py','results/'+plan_name+'.json','results/wp2-qc-recycling-paired-awgn.json']
    work=stage(name,files);shutil.copyfile(raw,work/'ingress.txt')
    witness=json.loads((work/files[-1]).read_bytes())['fixture_sha256']
    words=received_chunks(record['column_permutation'],witness)
    length=check_vectors(work,reads,words)
    run_tool(DEFAULT_BIN,'xvlog',['--sv',*rtl],work,'compile.txt')
    bench='tb_qc_column_channel' if record['column_permutation'] else 'tb_qc_cyclic_channel'
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps',bench,'-s','channel'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['channel','-R'],work,'sim.txt')
    marker=f'NEON_CYCLIC_CHANNEL_PASS clocks={length} chunks={len(reads)} releases=255'
    if marker not in (work/'sim.txt').read_text(errors='replace'): raise ValueError((work/'sim.txt').read_text(errors='replace')[-1200:])
    publish(name,work,files,['compile.txt','elab.txt','sim.txt','requests.hex','ingress.txt'],
            dict(record,source='Vivado 2019.1 native 28-bank on-chip ingress ring, physical request trace from causal software arbitration',
                 checked_receive_llrs=16*len(reads),zero_ingress_backpressure=True,physical_collisions=0,
                 incorrect_soft_samples=0,physical_banks=28,rows_per_bank=2048,receiver_oracle_sha256=witness['channel.bin'],
                 excludes='synthesized request scheduler, local holding and delivery to the 267 arithmetic lanes, business output'))


def main(forced,prefix,lookahead,save,xsim,reordered=False):
    first,last=geometry(reordered);starts,writes,admission,raw=inputs(forced)
    if reordered: writes=column_write_times(writes)
    result,reads=schedule_reads(starts,writes,first,last,prefix,lookahead)
    result.update(column_permutation=237 if reordered else 0,column_pipeline_clocks=4 if reordered else 0)
    print(json.dumps(result,indent=2))
    if not (save or xsim): return
    name='wp2-qc-recycling-channel-'+('column-' if reordered else '')+('forced-' if forced else 'adaptive-')+'plan'
    dest=ROOT/'build'/name;dest.mkdir(exist_ok=True,parents=True)
    with (dest/'reads.bin').open('wb') as f: reads.tofile(f)
    result.update(source='Causal per-bank software scheduler driven by received chunks and native word admission; no complete decoder throughput measurement',
                  forced=forced,schedule_sha256=digest(dest/'reads.bin'),ingress_sha256=digest(raw),
                  admission_sha256=admission['evidence_sha256']['visits.txt'],runner_sha256=digest(Path(__file__)),
                  excludes='physical request arbitration, local chunk staging and dispatch to the check pins')
    write_plan(ROOT/'results'/(name+'.json'),result)
    if xsim: native(name[:-4]+'xsim',name,reads,raw,result)


def implement_column_ring():
    name='wp2-qc-recycling-channel-column-ooc'
    tcl='vivado/wp2_unit.tcl'
    files=['rtl/llr_rate_fifo.sv','rtl/qc_cyclic_channel.sv','rtl/qc_column_reorder.sv',
           tcl,'vivado/group.xdc','tools/wp2_qc_channel_reads.py']
    work=stage(name,files)
    retries=run_synthesis(work,tcl,['neon_qc_column_channel'])
    metrics=read_metrics(work)
    if (metrics['uram'],metrics['bram36_equivalent'],metrics['dsp'])!=(28,0,0):
        raise ValueError('Wrong hard-memory geometry in the placed input ring')
    logs=['native.txt','utilization.rpt','route.rpt','timing.rpt','unit.dcp','drc.rpt','internal-paths.txt']
    publish(name,work,files,logs+retries,dict(source='Vivado 2019.1 SLR3 column permutation and 28 physically indexed ingress banks',
        physical_chunks=BANKS*ROWS,physical_dp_symbols=4*BANKS*ROWS,metrics=metrics,
        register_paths=dict(line.split(' ',1) for line in (work/'internal-paths.txt').read_text().splitlines()),
        excludes='on-chip request arbitration, staging, arithmetic lanes, BCH and business output'))


if __name__=='__main__':
    cli=ArgumentParser(description=__doc__);cli.add_argument('--forced',action='store_true')
    cli.add_argument('--prefix',type=int);cli.add_argument('--lookahead',type=int)
    cli.add_argument('--save',action='store_true');cli.add_argument('--xsim',action='store_true')
    cli.add_argument('--reordered',action='store_true')
    cli.add_argument('--ooc',action='store_true',help='place and route the column permutation and physical ring')
    args=cli.parse_args()
    if args.ooc: implement_column_ring()
    else:
        main(args.forced,args.prefix if args.prefix is not None else (120 if args.reordered else 108),
             args.lookahead if args.lookahead is not None else (128 if args.reordered else 96),
             args.save,args.xsim,args.reordered)

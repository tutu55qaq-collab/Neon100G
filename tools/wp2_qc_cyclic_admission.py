"""Replay measured receiver decisions against the cyclic independent-word admission RTL."""
from argparse import ArgumentParser
from bisect import bisect_right
from collections import deque
import json

from common import DEFAULT_BIN,ROOT,digest,run_tool,stage
from wp2_hardware import publish


BASE='wp2-qc-full-272-leading-strict-period25-oldest-adaptive-balance-255-xsim'
RTL='rtl/qc_cyclic_admission.sv'
TB='sim/tb_qc_cyclic_admission.sv'


def packed(entries,width):
    return sum(value<<(width*j) for j,value in enumerate(entries))


def main(forced,long_run,single=False,epochs=None):
    groups=epochs or 14
    lead=(epochs-8)*84 if epochs else 0
    name='wp2-qc-recycling-admission-'+(f'layer{epochs}-' if epochs else '')+('single-' if single else '')+('forced-' if forced else 'adaptive-')+('long-' if long_run else '')+'xsim'
    if epochs:
        samples='results/wp2-qc-recycling-layer-awgn-'+('160-165' if long_run else '165-witness-vectors')+'.json'
        models=[samples,f'results/wp2-qc-recycling-layer{epochs}-fabric.json']
    else: models=['results/wp2-qc-sixbit.json','results/wp2-qc-adaptive.json','results/wp2-qc-recycling-paired-fabric.json']
    full='results/'+BASE+'.json'
    sources=[RTL,TB,'tools/wp2_qc_cyclic_admission.py',full,*models]
    work=stage(name,sources)
    run=json.loads((work/full).read_bytes())
    fabric=json.loads((work/sources[-1]).read_bytes())
    trace=ROOT/'build'/BASE/'ingress.txt'
    if digest(trace)!=run['evidence_sha256']['ingress.txt']:
        raise ValueError('Changed native input cadence')
    prefix=[0]
    for line in trace.open(encoding='ascii'):
        prefix.append(prefix[-1]+16*int(line.partition(' ')[0]))
    slack=84*groups-5-lead-fabric['last_arithmetic_write_clock']
    if prefix[-1]!=255*65536 or slack<0 or fabric['next_visit_clock']!=84*groups:
        raise ValueError('Unexpected slot or ingress geometry')
    data=json.loads((work/models[0]).read_bytes())
    if epochs:
        observations=next(p['observations'] for p in data['points'] if p['target_pre_fec']==.0165)
        rows=sorted(observations,key=lambda r:r['seed'])
        seeds=[r['seed'] for r in rows]
        stops=[int(d) for r in rows for d in r['passes']]
        flags=b''.join(bytes.fromhex(r['stop_flags_hex']) for r in rows)
    else:
        inner=json.loads((work/models[1]).read_bytes())
        rows=next(p['observations'] for p in inner['points'] if p['target']==.0165 and not p['clip'])
        inner_by_seed={r[0]:r[-2] for r in rows}
        rows=next(p['observations'] for p in data['points'] if p['target']==.0165 and p['sixth_outer_condition']=='all_57_zero_syndromes')
        rows=sorted(rows,key=lambda r:r[0]) if long_run else [next(r for r in rows if r[0]==28570723)]
        seeds=[r[0] for r in rows]
        stops=[int(d) for r in rows for d in r[-1]]
        inner_stops=[int(d) for r in rows for d in inner_by_seed[r[0]]]
        if any(a!=b and (a,b)!=(6,7) for a,b in zip(stops,inner_stops)):
            raise ValueError('Inner and sixth-pass outer decisions disagree with the native fixture')
        flags=bytes(1<<(n-1) if n==s else 128 for s,n in zip(stops,inner_stops))
    if len(flags)!=len(stops) or len(stops)!=255*len(seeds): raise ValueError('Short syndrome fixture')
    periods=len(prefix)-1
    freed=[[-1]*3 for _ in range(groups)]
    history=deque()
    launches=[];completed={};word=checks=peak=outer_at_six=visits=0
    wheel_origin=None
    with (work/'visits.txt').open('w',encoding='ascii',newline='\n') as f:
        while len(completed)<len(stops):
            clock=84*visits;group=visits%groups
            epoch,at=divmod(clock,periods)
            llrs=min(len(stops)*65536,epoch*prefix[-1]+prefix[at])
            peak=max(peak,llrs-word*65536)
            available=min(3,llrs//65536-word)
            wheel=visits-wheel_origin if wheel_origin is not None else 0
            ids=[0]*3;rounds=[0]*3;active=first=taken=0
            for j,owner in enumerate(freed[group]):
                if owner<0:
                    if taken==available or (single and taken==1) or (forced and not ((wheel%groups)%2==(wheel//groups)%2 and j==(wheel//(groups*2))%3)):
                        continue
                    owner=word;freed[group][j]=owner;word+=1;taken+=1
                    launches.append(clock);first|=1<<j
                    if wheel_origin is None: wheel_origin=visits
                distance=clock-launches[owner]
                if distance%(84*groups):
                    raise ValueError('A word moved away from its physical addresses')
                rounds[j]=1+distance//(84*groups);ids[j]=owner;active|=1<<j;checks+=1
            history.append((group,ids,rounds,active))
            dg,dids,dc,dvalid=(0,[0]*3,[0]*3,0) if len(history)<groups else history.popleft()
            iz=oz=final=0
            for j in range(3):
                if not dvalid&(1<<j): continue
                seq=dids[j];count=dc[j]
                if flags[seq]&(1<<(count-1)): iz|=1<<j
                if count==6 and flags[seq]&128:
                    oz|=1<<j
                    if not (iz&(1<<j)): outer_at_six+=1
                stop=count==(6 if forced else stops[seq])
                if stop:
                    if freed[dg][j]!=seq or seq in completed: raise ValueError('Inconsistent physical slot reuse')
                    freed[dg][j]=-1;final|=1<<j;completed[seq]=(clock+79,count)
            f.write(f'{int(forced)} {available} {group} {taken} {active:x} {first:x} {packed(ids,16):x} {packed(rounds,3):x} '
                    f'{dg} {dvalid:x} {iz:x} {oz:x} {packed(dids,16):x} {final:x} {packed(dc,3):x}\n')
            visits+=1
    wrapper='sim/qc_admission_configuration.sv'
    (work/wrapper).write_text(f'module qc_admission_configuration; tb_qc_cyclic_admission #(.GROUPS({groups}),.MAX_STARTS({1 if single else 3})) test(); endmodule\n',encoding='ascii')
    run_tool(DEFAULT_BIN,'xvlog',['--sv',RTL,TB,wrapper],work,'compile.txt')
    run_tool(DEFAULT_BIN,'xelab',['--mt','2','--timescale','1ns/1ps','qc_admission_configuration','-s','admission'],work,'elab.txt')
    run_tool(DEFAULT_BIN,'xsim',['admission','-R'],work,'sim.txt')
    marker=f'NEON_CYCLIC_ADMISSION_PASS visits={visits} starts={word} issues={checks} words={word}'
    if marker not in (work/'sim.txt').read_text(errors='replace'):
        raise ValueError((work/'sim.txt').read_text(errors='replace')[-1200:])
    def arrival(seq):
        # Clock of the last soft bit of this complete codeword.
        sf,local=divmod(seq,255)
        return sf*periods+bisect_right(prefix,(local+1)*65536-1)
    witness=255*seeds.index(28570723)+5
    capacity=229376 if epochs else 57344
    record=dict(source='Vivado 2019.1 admission and independent stop-control XSim; syndrome flags replay independently decoded receive decisions',
                force_six=forced,word_count=word,visited_groups=visits,issued_word_iterations=checks,
                retired_words=word,witness_seed=28570723,witness_sixth_word_passes=completed[witness][1],retired_once=True,
                issued_or_retired_tag_errors=0,late_decisions=0,stale_feedback_rejected=True,
                source_superframes=len(rows),source_cadence_sha256=digest(trace),peak_waiting_llrs=peak,
                peak_waiting_dp_symbols=peak//4,fifo_dp_symbol_capacity=capacity,
                fits_stated_fifo_without_other_waiting_storage=peak<=capacity*4,
                max_admission_wait_clocks=max(t-arrival(i) for i,t in enumerate(launches)),
                outer_zero_only_at_six_observed=outer_at_six,decision_delay_after_final_arithmetic_clocks=slack,
                application_port_measured=False,excludes='first-use data storage, on-chip syndrome calculation, BCH/CRC and full-rate payload output')
    if single: record['max_new_words_per_visit']=1
    if epochs: record.update(group_count=epochs,grant_before_arithmetic_clocks=lead)
    publish(name,work,sources+[wrapper],['visits.txt','compile.txt','elab.txt','sim.txt'],record)


if __name__=='__main__':
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('--forced',action='store_true')
    parser.add_argument('--long',action='store_true',help='replay all 64 consecutive 1.65 percent noise seeds')
    parser.add_argument('--single',action='store_true',help='admit at most one new word at each 84-clock visit')
    parser.add_argument('--permuted-epochs',type=int,choices=range(8,15))
    args=parser.parse_args();main(args.forced,args.long,args.single,args.permuted_epochs)

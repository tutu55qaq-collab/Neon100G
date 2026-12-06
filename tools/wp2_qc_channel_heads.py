"""Check an indexed ingress reader with one sequential prefix and bounded per-word cursors."""
from argparse import ArgumentParser
from array import array
from collections import Counter
import json

from common import ROOT,digest,write_plan
from wp2_qc_channel_reads import BANKS,CHUNKS,PIPE,ROWS,column_write_times,geometry,inputs


def descriptors(first,cut,banks):
    # A bank sees only every 28th received chunk. Word origins have seven
    # possible bank rotations because 4096 mod 28 is eight.
    table=[]
    for residue in range(banks):
        indices=range(residue,len(first),banks)
        prefix=[i for i in indices if first[i]<cut]
        suffix=sorted((i for i in indices if first[i]>=cut),key=lambda i:(first[i],i))
        table.append((prefix,suffix))
    return table


def simulate(forced,cut,window,ahead,save=False,prefix_bias=0,tail_heads=12,stripe=1,fixed_priority=False,single=False,pending=3,epochs=None):
    first,last=geometry(True,epochs)
    starts,raw_writes,admission,raw=inputs(forced,single,epochs)
    lead=admission.get('grant_before_arithmetic_clocks',0)
    writes=column_write_times(raw_writes)
    if stripe not in (1,2,4): raise ValueError('A bank stripe must divide a received word and the ring width')
    banks=BANKS//stripe;word_size=CHUNKS//stripe
    if stripe>1:
        if writes[::stripe]!=writes[stripe-1::stripe]: raise ValueError('A physical stripe straddles two write clocks')
        writes=writes[::stripe]
        first=[min(first[i:i+stripe]) for i in range(0,CHUNKS,stripe)]
        last=[max(last[i:i+stripe]) for i in range(0,CHUNKS,stripe)]
    table=descriptors(first,cut,banks)
    length=starts[-1]+lead+max(last)+200
    grants=Counter(starts);head=0
    admitted=array('H')
    for tick in range(length):
        head+=grants[tick];admitted.append(head)
    requested=array('i',[-1])*len(writes)
    occupancy=array('i',[0])*(length+PIPE+2)
    misses=late=overwrite=peak_candidates=prefix_misses=tail_misses=0
    for bank in range(banks):
        # Prefix words retain the ingress order. Suffix cursors become
        # visible on the actual grant edge and compete on first-use time.
        programs=[table[(bank-w*word_size)%banks] for w in range(len(starts))]
        pword=ppos=opened=0;cursors={}
        for t,head in enumerate(admitted):
            while opened<head:
                cursors[opened]=0;opened+=1
            has_prefix=pword<len(starts) and pword<head+pending
            chosen=None;due=1<<30
            if has_prefix:
                i=programs[pword][0][ppos];c=pword*word_size+i;wr=writes[c]
                if wr<t:
                    deadline=writes[pword*word_size]+(word_size-1)//banks+lead+first[i]-PIPE
                    if fixed_priority or t>=deadline-ahead:
                        chosen=(-1,i);due=-(1<<30) if fixed_priority else deadline-prefix_bias
            for slot,(w,pos) in enumerate(cursors.items()):
                if slot==tail_heads: break
                i=programs[w][1][pos]
                deadline=starts[w]+lead+first[i]-PIPE
                if deadline-window>t: continue
                if deadline<due: chosen=(w,i);due=deadline
            peak_candidates=max(peak_candidates,len(cursors))
            if chosen is None: continue
            w,i=chosen
            if w<0:
                w=pword;ppos+=1
                if ppos==len(programs[w][0]): pword+=1;ppos=0
            else:
                pos=cursors[w]+1
                if pos==len(programs[w][1]): del cursors[w]
                else: cursors[w]=pos
            c=w*word_size+i
            if requested[c]>=0 or writes[c]>=t: raise ValueError('Duplicate or unwritten soft input')
            requested[c]=t;returned=t+PIPE;required=starts[w]+lead+first[i]
            if returned>required:
                misses+=1;late=max(late,returned-required)
                if first[i]<cut: prefix_misses+=1
                else: tail_misses+=1
            if c+banks*ROWS<len(writes) and t>=writes[c+banks*ROWS]: overwrite+=1
            occupancy[returned]+=1;occupancy[max(returned,starts[w]+lead+last[i])+1]-=1
    if min(requested)<0: raise ValueError('Missing first-use reads')
    total=peak=0
    for step in occupancy: total+=step;peak=max(peak,total)
    if total: raise ValueError('Unbalanced local retention')
    record=dict(source='Physical-bank software replay with a sequential prefix cursor and granted tail cursors',
        cut=cut,tail_lookahead=window,prefix_lookahead=ahead,prefix_bias=prefix_bias,tail_heads=tail_heads,
        banks_per_address=stripe,independent_read_addresses=banks,
        received_prefix_has_priority=fixed_priority,
        maximum_new_words_per_visit=1 if single else 3,pending_words_to_prefetch=pending,
        forced=forced,words=len(starts),
        read_requests=stripe*len(requested),late_chunks=stripe*misses,prefix_misses=stripe*prefix_misses,tail_misses=stripe*tail_misses,
        max_lateness=late,overwritten=overwrite,
        peak_staging_chunks=stripe*peak,peak_staging_bits=64*stripe*peak,peak_tail_contexts_per_bank=peak_candidates,
        input_sha256=digest(raw),visits_sha256=admission['evidence_sha256']['visits.txt'])
    if save:
        name='wp2-qc-recycling-channel-heads-'+(f'layer{epochs}-' if epochs else '')+('single-' if single else '')+('forced' if forced else 'adaptive')
        folder=ROOT/'build'/name;folder.mkdir(exist_ok=True,parents=True)
        with (folder/'reads.bin').open('wb') as f:
            array('i',(t for t in requested for _ in range(stripe))).tofile(f)
        record['requests_sha256']=digest(folder/'reads.bin')
        if epochs: record.update(group_count=epochs,grant_before_arithmetic_clocks=lead)
        write_plan(ROOT/'results'/(name+'.json'),record)
    return record


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('--cut',type=int,default=160)
    p.add_argument('--suffix',type=int,default=140);p.add_argument('--prefix',type=int,default=160)
    p.add_argument('--forced',action='store_true');p.add_argument('--save',action='store_true')
    p.add_argument('--bias',type=int,default=0)
    p.add_argument('--heads',type=int,default=12)
    p.add_argument('--stripe',type=int,choices=(1,2,4),default=1)
    p.add_argument('--fixed-priority',action='store_true')
    p.add_argument('--single',action='store_true');p.add_argument('--pending',type=int,default=3)
    p.add_argument('--permuted-epochs',type=int,choices=range(8,15))
    args=p.parse_args()
    print(json.dumps(simulate(args.forced,args.cut,args.suffix,args.prefix,args.save,args.bias,args.heads,args.stripe,args.fixed_priority,args.single,args.pending,args.permuted_epochs),indent=2))

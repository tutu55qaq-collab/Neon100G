"""Replay a causal nine-group reader. All requests follow their word's actual grant."""
from argparse import ArgumentParser
from array import array
from collections import Counter
import json

from common import ROOT,digest,write_plan
from wp2_qc_channel_reads import BANKS,CHUNKS,PIPE,ROWS,column_write_times,geometry,inputs


STRIPE=4
BANK_GROUPS=BANKS//STRIPE
WORD=CHUNKS//STRIPE


def descriptors(epochs=9):
    first,last=geometry(True,epochs)
    first=[min(first[i:i+STRIPE]) for i in range(0,CHUNKS,STRIPE)]
    last=[max(last[i:i+STRIPE]) for i in range(0,CHUNKS,STRIPE)]
    table=[sorted(range(b,WORD,BANK_GROUPS),key=lambda j:(first[j],j)) for b in range(BANK_GROUPS)]
    return first,last,table


def schedule(forced,window,save=True,oldest=False,epochs=9,source_data=None):
    first,last,program=descriptors(epochs)
    if source_data and save: raise ValueError('A native grant record is required to publish this physical request oracle')
    starts,writes,admission,raw=source_data or inputs(forced,True,epochs)
    lead=admission['grant_before_arithmetic_clocks']
    writes=column_write_times(writes)
    if writes[::STRIPE]!=writes[STRIPE-1::STRIPE]: raise ValueError('A physical stripe spans two writes')
    written=writes[::STRIPE]
    end=starts[-1]+lead+max(last)+160
    occupancy=array('i',[0])*(end+PIPE+2)
    reads=array('i',[-1])*len(written)
    missed=overwrite=late=alive_peak=0
    grant_at={t:w for w,t in enumerate(starts)}
    if len(grant_at)!=len(starts): raise ValueError('The single-start controller granted twice')
    for b in range(BANK_GROUPS):
        active={}
        for t in range(end):
            if oldest:
                selected=next((w for w,(due,_,_) in active.items() if due-window<=t),None)
            else: selected=min(active,key=lambda w:(active[w][0],w),default=None)
            if selected is not None:
                due,pos,seq=active[selected]
                if due-window<=t:
                    i=seq[pos];c=WORD*selected+i
                    if written[c]>=t or reads[c]>=0: raise ValueError('Unwritten or duplicate receive stripe')
                    reads[c]=t
                    returned=t+PIPE
                    if t>due: missed+=1;late=max(late,t-due)
                    if c+BANK_GROUPS*ROWS<len(written) and written[c+BANK_GROUPS*ROWS]<=t: overwrite+=1
                    occupancy[returned]+=1;occupancy[max(returned,starts[selected]+lead+last[i])+1]-=1
                    if pos+1==len(seq): del active[selected]
                    else: active[selected]=(starts[selected]+lead+first[seq[pos+1]]-PIPE,pos+1,seq)
            new=grant_at.get(t)
            if new is not None:
                seq=program[(b-new*WORD)%BANK_GROUPS]
                active[new]=(t+lead+first[seq[0]]-PIPE,0,seq)
            alive_peak=max(alive_peak,len(active))
        if active: raise ValueError('Pending receive stripes at end of trace')
    if min(reads)<0: raise ValueError('Some received stripes were never issued')
    peak=resident=0
    for delta in occupancy: resident+=delta;peak=max(peak,resident)
    if resident: raise ValueError('Unbalanced retained values')
    counts=Counter(t//84 for t in starts)
    result=dict(source=('Software grant and read model' if source_data else 'Causal software replay of the measured native grants and the unchanged raw receive cadence'),
        groups=epochs,forced=forced,words=len(starts),window=window,oldest_eligible_first=oldest,read_pipeline=PIPE,grant_before_first_arithmetic_clocks=lead,
        first_use_min=min(first),last_use_max=max(last),raw_chunks_read=STRIPE*len(reads),late_chunks=STRIPE*missed,
        maximum_lateness=late,overwritten_chunks=STRIPE*overwrite,maximum_active_words_per_group=alive_peak,
        maximum_grants_per_visit=max(counts.values()),peak_staging_bits=64*STRIPE*peak,
        raw_cadence_sha256=digest(raw),visits_sha256=admission['evidence_sha256']['visits.txt'],application_port_measured=False)
    if save:
        name=f'wp2-qc-recycling-grant-reader-{epochs}-'+('forced' if forced else 'adaptive')+('-oldest' if oldest else '')+f'-w{window}'
        folder=ROOT/'build'/name;folder.mkdir(exist_ok=True,parents=True)
        with (folder/'reads.bin').open('wb') as f: array('i',(t for t in reads for _ in range(STRIPE))).tofile(f)
        result['requests_sha256']=digest(folder/'reads.bin')
        write_plan(ROOT/'results'/(name+'.json'),result)
    return result


if __name__=='__main__':
    p=ArgumentParser(description=__doc__);p.add_argument('--forced',action='store_true')
    p.add_argument('--window',nargs='+',type=int,default=[96]);p.add_argument('--oldest',action='store_true')
    p.add_argument('--permuted-epochs',type=int,choices=range(8,15),default=9);args=p.parse_args()
    for n in args.window: print(json.dumps(schedule(args.forced,n,oldest=args.oldest,epochs=args.permuted_epochs),indent=2))

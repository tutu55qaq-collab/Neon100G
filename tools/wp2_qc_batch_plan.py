"""Schedule successive lifted groups and budget native ports for a word-parallel batch."""
import json
from common import ROOT, digest
from wp2_qc_link_banks import allocation, live_slots


def schedule(rows, links, lanes_per_word, latency=9, strided=False):
    groups=256//lanes_per_word
    # A group read must occur strictly after the producer's synchronous RAM
    # write. Charge a further read cycle for the streaming adjacent-group window.
    gaps=[]
    for r in range(29):
        incoming=[x for x in links if x['consumer']==r and x['producer']==(r-1)%29]
        cost=[]
        for delta in range(groups):
            required=0
            for link in incoming:
                offset,tail=(link['shift']%groups,0) if strided else divmod(link['shift'],lanes_per_word)
                for g in range(groups):
                    sources=[(delta+g+offset)%groups]
                    if tail: sources.append((delta+g+offset+1)%groups)
                    required=max(required,max(sources)+latency-(groups+g))
            cost.append(max(0,required))
        gaps.append(cost)
    # End the pass on the same cyclic phase at which the next pass starts.
    states={0:(0,[0])}
    for r in range(1,29):
        nxt={}
        for start,(count,path) in states.items():
            for next_start in range(groups):
                item=(count+gaps[r][(next_start-start)%groups],path+[next_start])
                if next_start not in nxt or item<nxt[next_start]: nxt[next_start]=item
        states=nxt
    total,phase=min((count+gaps[0][(-end)%groups],path) for end,(count,path) in states.items())
    before=[gaps[r][(phase[r]-phase[r-1])%groups] for r in range(29)]
    # Recheck every read of every cyclic predecessor over three passes,
    # including writes consumed after crossing a pass boundary.
    last_write={};t=0;reads=0;smallest=None
    source={(x['consumer'],x['read_edge']):x for x in links}
    for turn in range(3):
        for r,row in enumerate(rows):
            t+=before[r]
            for i in range(groups):
                g=(phase[r]+i)%groups
                for e in range(len(row)):
                    x=source[r,e]
                    q,tail=(x['shift']%groups,0) if strided else divmod(x['shift'],lanes_per_word)
                    for prev in ((g+q)%groups, (g+q+1)%groups) if tail else ((g+q)%groups,):
                        key=x['producer'],x['write_edge'],prev
                        if key in last_write:
                            distance=t-last_write[key]
                            smallest=distance if smallest is None else min(smallest,distance)
                            if distance<latency: raise ValueError('Read of an in-flight layer update')
                            reads+=1
                # Publish the issue times only after reading all operands.
                for e in range(len(row)): last_write[r,e,g]=t
                t+=1
    return dict(groups_per_layer=groups,start_group=phase,bubbles_before_layer=before,bubbles_per_pass=total,
                clocks_per_pass=groups*29+total,required_issue_distance=latency,min_verified_distance=smallest,
                predecessor_group_reads_checked=reads)


def memory(lanes_per_word,words,state_bits=40):
    _,links=allocation();_,slots=live_slots(links);groups=256//lanes_per_word
    # Fold independent words into data width. Choose URAM for the deepest
    # rows first. At one batch in flight its check messages occupy 29*G rows.
    arrays=[(f'post{b}',lanes_per_word*words*6,s*groups) for b,s in enumerate(slots)]
    arrays.append(('check_messages',lanes_per_word*words*state_bits,29*groups))
    room=264;ultras=[0]*len(arrays)
    for i in sorted(range(len(arrays)),key=lambda i: -arrays[i][2]):
        count=(arrays[i][1]+71)//72
        ultras[i]=min(room,count);room-=ultras[i]
    return [(name,width,depth,u) for (name,width,depth),u in zip(arrays,ultras)]


def main():
    rows,links=allocation();cases=[]
    for lifts,words,strided in ((8,33,False),(16,17,False),(8,33,True),(16,17,True)):
        ordered=schedule(rows,links,lifts,strided=strided)
        cases.append(dict(words_per_batch=words,lifts_per_word=lifts,check_lanes=lifts*words,
                    lift_order='strided' if strided else 'adjacent',
                    forced_six_compute_ceiling_gbps=words*(512*3524*8/255)*.3125/(6*ordered['clocks_per_pass']),
                    schedule=ordered,one_batch_memory_arrays=memory(lifts,words),
                    one_batch_memory_arrays_38bit=memory(lifts,words,38)))
    record=dict(source='Constructive calculation, static cyclic group order, individual predecessor address checks',
                excludes='channel loading, batch turnover, stopping uneven words, deinterleaving and the application interface',
                graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),cases=cases)
    selected=cases[0]
    if selected['schedule']['bubbles_per_pass']!=0: raise ValueError('264-lane controller needs a bubble-free schedule')
    header=[]
    for name,values in (('qc_batch_start',selected['schedule']['start_group']),
                        ('qc_batch_start_strided',cases[2]['schedule']['start_group']),
                        ('qc_batch_ultra',[a[3] for a in selected['one_batch_memory_arrays']]),
                        ('qc_batch_ultra38',[a[3] for a in selected['one_batch_memory_arrays_38bit']])):
        header.extend([f'function automatic integer {name}(input integer index);','    case(index)'])
        header.extend(f'        {i}: {name}={v};' for i,v in enumerate(values))
        header.extend([f'        default: {name}=0;','    endcase','endfunction'])
    rom=ROOT/'rtl/qc_batch_layout.svh';rom.write_bytes(('\n'.join(header)+'\n').encode())
    record['controller_rom_sha256']=digest(rom)
    (ROOT/'results/wp2-qc-batch-plan.json').write_bytes((json.dumps(record,indent=2)+'\n').encode())
    print([(c['check_lanes'],c['schedule']['bubbles_per_pass'],c['forced_six_compute_ceiling_gbps']) for c in cases])


if __name__=='__main__': main()

"""Size a fixed-layer array and check its actual per-edge lift dependencies."""
from collections import Counter
import json
from common import ROOT,digest
from wp2_qc_link_banks import allocation


def main():
    rows,links=allocation()
    # Each of 29 local engines handles a group of eight every clock. A
    # helper shared by up to seven fixed layers supplies the remaining four
    # groups per layer in a 28-clock visit. Adjacent groups can be banked by parity.
    period=28;contexts=41;revisit=period*contexts
    issues={};helpers=Counter();active=Counter()
    for layer in range(29):
        phase=39*layer;group=0
        for t in range(period):
            issues[layer,group]=phase+t;group+=1;active[(phase+t)%period]+=8
            if (phase+t)%period//4==layer%7:
                helper=layer//7
                helpers[helper,(phase+t)%period]+=1
                issues[layer,group]=phase+t;group+=1;active[(phase+t)%period]+=8
        if group!=32: raise ValueError('Incomplete lifted layer')
    if max(helpers.values())!=1 or max(active.values())>272: raise ValueError('Helper contention')
    reads=0;min_gap=revisit
    for edge in links:
        p,r=edge['producer'],edge['consumer'];shift=edge['shift']
        for z in range(256):
            read=issues[r,z//8]+(revisit if r<=p else 0)
            write=issues[p,((z+shift)%256)//8]
            min_gap=min(min_gap,read-write);reads+=1
    if min_gap<9: raise ValueError('Fixed layer reads a value still in flight')
    # Assignment cycles through every physical context before that context's
    # seventh visit. New words arrive once every six visits in the ideal stream.
    contexts_used={(6*n)%contexts for n in range(contexts)}
    if len(contexts_used)!=contexts: raise ValueError('Six-pass injection aliases contexts')
    pairs=Counter((a['producer'],a['consumer']) for a in links)
    # Direct fixed point-to-point RAMs may pack all edges between the same
    # two layers. This is optimistic about unequal rotation and RAM depth.
    pair_ports=sum((48*edges+71)//72 for edges in pairs.values())
    message_ports=(29*8*38+71)//72
    # Even relaying the stored messages through the otherwise unused bits
    # of these fixed point-to-point links must carry a pass's messages across
    # every cut in the layer ring. Let all spare bits participate ideally.
    spare={pair:(-48*count)%72 for pair,count in pairs.items()}
    wraps=[sum(bits for (p,r),bits in spare.items() if (cut-p)%29<((r-p)%29 or 29)) for cut in range(29)]
    missing=29*8*38-min(wraps)
    # A second construction folds each set of seven layers onto 64 checks
    # and assigns the final row to sixteen checks. A 12-clock layer offset
    # visits all seven four-clock residues modulo 28 without collisions.
    segments=(7,7,7,7,1);epoch=13*28
    per_engine=Counter();next_issue={}
    for r in range(29):
        width=64 if r<28 else 16
        for g in range(256//width):
            tick=12*r+g
            next_issue[r,g]=tick;per_engine[min(r//7,4),tick%28]+=1
    if max(per_engine.values())!=1: raise ValueError('Overlapping check lanes in segmented pipeline')
    margin=epoch
    for edge in links:
        p,r=edge['producer'],edge['consumer']
        for z in range(256):
            src=(z+edge['shift'])%256
            w=next_issue[p,src//(64 if p<28 else 16)]
            t=next_issue[r,z//(64 if r<28 else 16)]+(epoch if p>=r else 0)
            margin=min(margin,t-w)
    if margin<9 or len({6*n%13 for n in range(13)})!=13: raise ValueError('Invalid segmented dependency or admission phase')
    record=dict(source='Static topology and physical-port calculation on the frozen QC graph',
                graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),dedicated_8_lane_engines=29,
                helper_8_lane_engines=5,peak_lifted_checks=max(active.values()),checks_per_28_clocks=sum(active.values()),
                context_slots=contexts,cycles_between_passes=revisit,checked_scalar_dependencies=reads,
                smallest_predecessor_issue_distance=min_gap,assumed_required_issue_distance=9,
                forced_six_compute_ceiling_gbps=(512*3524*8/255)*.3125/(6*period),
                distinct_producer_consumer_pairs=len(pairs),ideal_72bit_ports_for_direct_pair_posteriors=pair_ports,
                ideal_72bit_ports_for_dedicated_check_messages=message_ports,
                minimum_dedicated_direct_ports=pair_ports+message_ports,available_after_routed_periphery=264+524,
                ideal_message_relay_with_same_link_lifetimes=dict(spare_bits_each_layer_cut=wraps,
                    smallest_spare_cut=min(wraps),minimum_ports_with_ideal_message_relay=pair_ports+(missing+71)//72),
                segmented_schedule=dict(layers_per_engine=segments,lanes_per_engine=[64,64,64,64,16],word_slots=13,
                    pass_revisit_clocks=epoch,word_visits_every_clocks=28,verified_predecessor_reads=reads,
                    minimum_issue_distance=margin,extra_gap_clocks_in_each_28_for_last_layer=12,
                    physical_memory_allocation_verified=False,application_port_measured=False),
                extra_helper_ports_charged=False,application_port_measured=False,
                interpretation='The calculations rule out separate RAMs for each producer/consumer pair in this mapping. Sharing ports across pairs or changing the representation is required.')
    (ROOT/'results/wp2-qc-fixed-layer-plan.json').write_bytes((json.dumps(record,indent=2)+'\n').encode())
    print(record)


if __name__=='__main__': main()

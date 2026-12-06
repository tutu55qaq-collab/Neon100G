"""Pack concurrent 18-bit posterior streams into shared 36-bit block-RAM words."""
from collections import Counter, defaultdict
import json

from common import ROOT, digest, write_plan
from wp2_qc_recycling_fabric import PERIOD, VISIT, block_ram_layout, common_addresses, exceptional_layout, graph_paths, shifted_mask
from wp2_qc_recycling_ports import recycle


NAME = 'wp2-qc-recycling-paired-fabric'
PLAN = 'results/'+NAME+'.json'
SCHEDULE = dict(starts=[0,9,61,82,113,165,200,249,262,322,359,398,435,475,513,569,620,629,693,703,747,815,866,878,938,952,999,1016,1072],
                rotations=[0,0,131,159,159,160,180,33,45,160,160,238,20,33,46,92,220,220,77,77,78,185,39,42,196,196,214,221,9],lift_multiplier=237)


def pair_streams(fields,occupied,slack=8):
    # A single synchronous 512 x 36 write and an independently addressed
    # 36-bit read replace two independent read-before-write orbit generators.
    groups = defaultdict(dict)
    for i,field in enumerate(fields):
        if i in occupied:
            continue
        for late in range(min(slack+1,field['low'])):
            high = shifted_mask(field['mask'],late)
            for early in range(min(slack+1,field['low']-late)):
                low = field['low']-late-early
                if low+(PERIOD if high else 0)>=512:
                    continue
                choices = groups[low,high]
                if i not in choices or late+early<sum(choices[i]):
                    choices[i] = late,early
    candidates = []
    for profile,choices in groups.items():
        if len(choices)>=2:
            order = sorted(choices,key=lambda i:sum(choices[i]))
            cost = sum(choices[order[0]])+sum(choices[order[1]])
            candidates.append((cost,-len(order),profile,order,choices))
    used = set(occupied)
    packed = []
    for _,_,(low,mask),order,choices in sorted(candidates):
        available = [i for i in order if i not in used]
        for pos in range(0,len(available)-1,2):
            data = []
            for i in available[pos:pos+2]:
                late,early = choices[i]
                for p,age in enumerate(fields[i]['lag']):
                    q = (p+late)%PERIOD
                    if age!=late+early+low+PERIOD*((mask>>q)&1):
                        raise ValueError('The paired read would occur at a different scalar check')
                used.add(i)
                data.append([i,late,early])
            packed.append(dict(low=low,high_phases=format(mask,'021x'),fields=data))
    return packed,used


def main(schedule=SCHEDULE,name=NAME,pair_slack=8,pinned=False):
    fields,spill = graph_paths(**schedule)
    ultra,taken = common_addresses(fields,slack=44)
    paired,used = pair_streams(fields,taken,pair_slack)
    extra,assignment = exceptional_layout(spill,schedule,pinned)
    depths = {i:v['depth'] for i,v in enumerate(fields) if i not in used}
    depths.update({len(fields)+j:recycle(v)[0] for j,v in enumerate(extra)})
    blocks = block_ram_layout(depths)
    for bank in blocks:
        capacity = 2048 if bank['primitive']=='RAMB36E2' else 1024
        end = 0
        for i,base,depth in bank['ports']:
            if i in used or base<end or depth!=depths[i] or base+depth>capacity:
                raise ValueError('Invalid disjoint posterior bank range')
            end = base+depth
            used.add(i)
    if used!=set(range(len(fields)+len(extra))):
        raise ValueError('Incomplete set of real posterior fields')
    layout = dict(schedule=schedule,ultra=ultra,paired=paired,blocks=blocks,exceptional=assignment)
    if pinned: layout['pinned_helper_reads']=True
    path = ROOT/'build'/name/'layout.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    write_plan(path,layout)
    sizes = Counter(b['primitive'] for b in blocks)
    bram = sizes['RAMB36E2']+(sizes['RAMB18E2']+len(paired))*.5
    visit=schedule.get('visit_clocks',VISIT)
    result = dict(source='Complete per-phase 267-lane graph and physical storage allocation; capacity is a subtotal before receiver integration',
                  layout_sha256=digest(path),graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),schedule=schedule,
                  scalar_edges_per_three_words=3*830*256,paired_streams=2*len(paired),paired_ramb18=len(paired),
                  remaining_independent_address_ports=sum(len(b['ports']) for b in blocks),
                  independent_ramb18=sizes['RAMB18E2'],independent_ramb36=sizes['RAMB36E2'],
                  direct_posterior_uram=len(ultra),local_state_uram=141,
                  posterior_bram36=bram,with_front_backend_bram36=36+bram,with_front_uram=16+141+len(ultra),
                  last_arithmetic_write_clock=max(schedule['starts'])+83+8,next_visit_clock=visit,
                  clocks_for_stop_before_next_visit=visit-(max(schedule['starts'])+83+8),
                  paired_boundary_ff=sum(18*(w+r) for b in paired for _,w,r in b['fields']),
                  ultra_boundary_ff=sum(18*(w+r) for b in ultra for _,w,r in b['fields']),
                  source_sha256={p:digest(ROOT/p) for p in ('tools/wp2_qc_recycling_paired.py','tools/wp2_qc_recycling_fabric.py',
                        'tools/wp2_qc_recycling_ports.py','tools/wp2_qc_link_banks.py','tools/wp2_qc_segmented_ports.py')},
                  excludes='first-use LLR loader, stop decision, ordered hard payload, routed area/timing and application throughput')
    if pair_slack!=8: result['maximum_pair_retiming_per_side']=pair_slack
    if pinned:
        result.update(pinned_helper_read_ports=len(extra),read_phase_adjustments=0,
            maximum_helper_write_delay=max((wp-w)%PERIOD for (wp,_,_),(w,_) in zip(assignment,spill)))
    write_plan(ROOT/'results'/(name+'.json'),result)
    print(json.dumps(result,indent=2))


def permuted_schedule(epochs):
    found=json.loads((ROOT/'results/wp2-qc-recycling-layer-permuted-search.json').read_bytes())
    if found['matrix_sha256']!=digest(ROOT/'results/wp2-qc-base.txt') or epochs*84<=max(found['last_write'],found['minimum_wrap']):
        raise ValueError('Invalid physical schedule or changed QC matrix')
    return dict(starts=found['starts'],rotations=found['rotations'],lift_multiplier=found['lift_multiplier'],
                layer_order=found['rows'],visit_clocks=epochs*84)


if __name__=='__main__':
    from argparse import ArgumentParser
    p=ArgumentParser();p.add_argument('--permuted-epochs',type=int,choices=range(8,15))
    p.add_argument('--pair-slack',type=int,default=8)
    p.add_argument('--pin-helper',action='store_true')
    args=p.parse_args();epochs=args.permuted_epochs
    if args.pair_slack<0 or args.pair_slack>=84: p.error('pair retiming must be within one issue period')
    if epochs:
        tag='' if args.pair_slack==8 else f'-delay{args.pair_slack}'
        main(permuted_schedule(epochs),f'wp2-qc-recycling-layer{epochs}{tag}'+('-pinned' if args.pin_helper else '')+'-fabric',args.pair_slack,args.pin_helper)
    elif args.pin_helper or args.pair_slack!=8:
        p.error('select the receive-layer schedule for this alternative port allocation')
    else: main()

"""Allocate the complete 267-check posterior traffic to physical, independently addressed RAM ports."""
from bisect import bisect_right
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import ceil

from common import ROOT, digest, write_plan
from wp2_qc_link_banks import allocation
from wp2_qc_recycling_ports import PERIOD, fixed_write, recycle
from wp2_qc_segmented_ports import banks


# One (layer, lift, clock) schedule. All 7424 entries and every inter-layer
# dependency are independently checked below against the frozen parity matrix.
START = (0,9,78,130,146,202,229,290,299,349,392,426,468,482,543,595,630,639,679,694,743,793,844,872,926,943,989,1037,1088)
ROTATION = (0,0,28,66,83,195,195,23,23,133,133,205,234,249,65,82,157,157,188,188,188,0,114,152,31,31,80,80,195)
VISIT = 14 * PERIOD
SLACK = 32
MASK = (1 << PERIOD) - 1
PLAN = 'results/wp2-qc-recycling-fabric.json'


def cyclic_graph(layer_order=None):
    rows,edges=allocation()
    if layer_order is None: return rows,edges
    if sorted(layer_order)!=list(range(len(rows))): raise ValueError('Invalid receive layer order')
    rows=[rows[i] for i in layer_order]
    by_column=defaultdict(list)
    for layer,row in enumerate(rows):
        for pin,(column,shift) in enumerate(row): by_column[column].append((layer,pin,shift))
    links=[]
    for column,items in by_column.items():
        for n,(to_layer,read_pin,shift) in enumerate(items):
            source,write_pin,old_shift=items[n-1]
            links.append(dict(column=column,producer=source,consumer=to_layer,read_edge=read_pin,
                              write_edge=write_pin,shift=(shift-old_shift)%256))
    return rows,links


def graph_paths(starts=START, rotations=ROTATION, lift_multiplier=35,layer_order=None,visit_clocks=VISIT):
    times, lanes = [], []
    helper_residues = Counter()
    used = set()
    if len(starts)!=29 or len(rotations)!=29 or lift_multiplier%2!=1:
        raise ValueError('Invalid layer placement or noninvertible lift order')
    for row, (start, rotation) in enumerate(zip(starts, rotations)):
        residue = (start + 20) % 21
        helper = 87 + helper_residues[residue]
        helper_residues[residue] += 1
        if helper > 88:
            raise ValueError('Too many simultaneous fourth lifts')
        row_times, row_lanes = [], []
        for z in range(256):
            index = (lift_multiplier*z - rotation) % 256
            block, local = divmod(index, 64)
            role = 3 if local == 63 else local % 3
            tick = start + 21*block + min(local//3,20)
            unit = 3*row + role if role < 3 else helper
            key = tick % PERIOD, unit
            if key in used:
                raise ValueError('A physical check was issued twice on one clock')
            used.add(key)
            row_times.append(tick)
            row_lanes.append(role)
        times.append(row_times)
        lanes.append(row_lanes)
    _, edges = cyclic_graph(layer_order)
    fields, spill = [], []
    for edge in edges:
        p, r, delta = edge['producer'], edge['consumer'], edge['shift']
        roles = [[] for _ in range(4)]
        for z in range(256):
            before = (z + delta) % 256
            w = times[p][before] + 8
            t = times[r][z] + (visit_clocks if r <= p else 0)
            if w >= t:
                raise ValueError('Current posterior is not ready at the dependent check')
            roles[lanes[r][z]].append((w,t,lanes[p][before],z))
        for role, pairs in enumerate(roles):
            if role == 3:
                spill.extend((w,t) for w,t,_,_ in pairs)
                continue
            waits = fixed_write(pairs)
            lag = [0]*PERIOD
            for (w,t,_,_), delay in zip(pairs,waits):
                index = (w+delay) % PERIOD
                if lag[index]:
                    raise ValueError('Permanent input needs two writes at the same time')
                lag[index] = t-w-delay
            depth, _ = recycle(lag)
            low = min(lag)
            if set(lag) - {low,low+PERIOD}:
                raise ValueError('Unexpected multi-epoch return profile')
            mask = sum(1 << k for k,v in enumerate(lag) if v != low)
            fields.append(dict(id=(edge['column'],r,role),lag=lag,depth=depth,low=low,mask=mask))
    if len(used)!=7424 or len(fields)*PERIOD+len(spill)!=830*256:
        raise ValueError('Incomplete layer or edge count')
    return fields, spill


def shifted_mask(bits, ticks):
    return ((bits << ticks) | (bits >> (PERIOD-ticks))) & MASK


def shortest_retime(members, slack=SLACK):
    # Different absolute ages can describe the same set of compatible
    # streams. Use the latest feasible minimum age to minimize actual FFs.
    first = members[0]
    best = None
    for late in range(min(slack+1,first['low'])):
        mask = shifted_mask(first['mask'],late)
        for low in range(first['low']-late,max(0,first['low']-late-slack-1),-1):
            if best and low<=best[0]: break
            settings = []
            for f in members:
                total = f['low']-low
                choices = (w for w in range(max(0,total-slack),min(total,slack)+1)
                           if shifted_mask(f['mask'],w)==mask)
                w = next(choices,None)
                if w is None: break
                settings.append((w,total-w))
            if len(settings)==len(members):
                best = low,mask,settings
                break
    if best is None: raise ValueError('Shared port was selected without a legal retiming')
    return best


def common_addresses(fields, slack=SLACK):
    # A write may move later, and a read earlier, using fixed local flops.
    # Sweep intervals of possible low ages for each rotated 84-phase bitmask.
    # Duplicate sets of members need only one representative legal waveform.
    by_mask = defaultdict(list)
    for index, f in enumerate(fields):
        for late in range(min(slack+1,f['low'])):
            mask = shifted_mask(f['mask'],late)
            high = f['low'] - late
            by_mask[mask].append((max(1,high-slack),high,index))
    options = {}
    for mask, intervals in by_mask.items():
        events = defaultdict(list)
        for low, high, index in intervals:
            events[low].append((index,1))
            events[high+1].append((index,-1))
        active = Counter()
        for low in sorted(events):
            for index, change in events[low]:
                active[index] += change
                if active[index] == 0:
                    del active[index]
            if len(active)>=2:
                options[tuple(sorted(active))] = (low,mask)
    possible = Counter(index for members in options for index in members)
    priority = [1 + 1.05*(f['depth']>1024) + 0.1/(1+possible[i]) + 0.001*f['depth']/1200 for i,f in enumerate(fields)]
    groups = [(sorted(members,key=priority.__getitem__,reverse=True),profile) for members,profile in options.items()]
    taken = set()
    selected = []
    for _ in range(123):
        best = None
        for members, key in groups:
            free = [i for i in members if i not in taken][:4]
            score = sum(priority[i] for i in free)
            if best is None or score > best[0]:
                best = score,free,key
        _, free, _ = best
        if not free:
            raise ValueError('Unable to use the remaining UltraRAM port')
        low,mask,settings = shortest_retime([fields[i] for i in free],slack)
        records = []
        for i,(late,early) in zip(free,settings):
            f = fields[i]
            for p, age in enumerate(f['lag']):
                new = (p+late) % PERIOD
                if age-late-early != low+PERIOD*((mask >> new)&1):
                    raise ValueError('Shared port disagrees with the original return time')
            records.append([i,late,early])
        selected.append(dict(low=low,high_phases=format(mask,'021x'),fields=records))
        taken.update(free)
    return selected,taken


def reserve_phases(ranges, capacity):
    # Assign unit transfers to an admissible clock with a bounded bipartite
    # matching. Short-lived values have the tightest deadlines.
    assigned = [[] for _ in range(PERIOD)]
    def insert(i,seen):
        for phase in ranges[i]:
            if phase in seen: continue
            seen.add(phase)
            bucket = assigned[phase]
            if len(bucket)<capacity:
                bucket.append(i)
                return True
            for pos,old in enumerate(bucket):
                if insert(old,seen):
                    bucket[pos]=i
                    return True
        return False
    for i in sorted(range(len(ranges)),key=lambda i:len(ranges[i])):
        if not insert(i,set()):
            raise ValueError('Fourth-lift transfers exceed the physical port count')
    phases = [None]*len(ranges)
    for phase,bucket in enumerate(assigned):
        for i in bucket: phases[i] = phase
    return phases


def exceptional_ports(spill):
    capacity = ceil(len(spill)/PERIOD)
    widths = range(len(spill))
    writes = reserve_phases([[(w+d)%PERIOD for d in range(min(8,(r-w-1)//2)+1)] for w,r in spill],capacity)
    later = [(writes[i]-w)%PERIOD for i,(w,_) in enumerate(spill)]
    reads = reserve_phases([[(r-d)%PERIOD for d in range(min(8,r-w-later[i]-1)+1)] for i,(w,r) in enumerate(spill)],capacity)
    # Insert no-data cycles explicitly so each READ_FIRST port has a
    # permutation, including its otherwise idle clocks, for address recycling.
    wr_count, rd_count = Counter(writes),Counter(reads)
    wr_pad = [p for p in range(PERIOD) for _ in range(capacity-wr_count[p])]
    rd_pad = [p for p in range(PERIOD) for _ in range(capacity-rd_count[p])]
    edges = [(writes[i],reads[i],i) for i in widths]
    ages = [r-w-later[i]-(r-reads[i])%PERIOD for i,(w,r) in enumerate(spill)]
    for w,r in zip(wr_pad,rd_pad):
        edges.append((w,r,len(ages)))
        ages.append((r-w)%PERIOD or PERIOD)
    count, assigned = banks(edges,PERIOD)
    if count!=capacity or min(ages)<=0:
        raise ValueError('Invalid fourth-lift bank allocation')
    profiles = [[0]*PERIOD for _ in range(count)]
    for w,r,i in edges:
        lag = profiles[assigned[i]]
        if lag[w] or (w+ages[i])%PERIOD!=r:
            raise ValueError('Inconsistent physical phase or duplicate write')
        lag[w]=ages[i]
    for lag in profiles: recycle(lag)
    return profiles, [(writes[i],reads[i],assigned[i]) for i in widths]


def exceptional_layout(spill,schedule,pinned=False):
    if not pinned: return exceptional_ports(spill)
    # All four exceptional lifts of one QC edge terminate at the same
    # arithmetic pin. Give that pin its own READ_FIRST stream at the exact
    # issue phase. Only its writes need matching inside their legal window.
    helpers=Counter();row_helper=[]
    for start in schedule['starts']:
        residue=(start+20)%21;row_helper.append(helpers[residue]);helpers[residue]+=1
    _,edges=cyclic_graph(schedule.get('layer_order'))
    groups=defaultdict(list);offset=0
    for edge in edges:
        bank=29*row_helper[edge['consumer']]+edge['read_edge']
        groups[bank].extend(range(offset,offset+4));offset+=4
    if offset!=len(spill) or sorted(groups)!=list(range(58)): raise ValueError('Incomplete physical helper pin inventory')
    assignment=[None]*len(spill);profiles=[]
    for bank in range(58):
        ids=groups[bank]
        reads=[spill[i][1]%PERIOD for i in ids]
        if len(set(reads))!=len(ids): raise ValueError('Two helper lifts consume the same physical pin')
        for slack in range(9):
            windows=[[(spill[i][0]+d)%PERIOD for d in range(min(slack,spill[i][1]-spill[i][0]-1)+1)] for i in ids]
            try:
                writes=reserve_phases(windows,1)
                break
            except ValueError:
                if slack==8: raise
        lag=[0]*PERIOD
        for i,wp,rp in zip(ids,writes,reads):
            w,r=spill[i];delay=(wp-w)%PERIOD
            if r<=w+delay or (wp+r-w-delay)%PERIOD!=rp: raise ValueError('Invalid helper write/read dependency')
            lag[wp]=r-w-delay;assignment[i]=(wp,rp,bank)
        empty_w=[p for p,v in enumerate(lag) if not v]
        empty_r=sorted(set(range(PERIOD))-set(reads))
        for wp,rp in zip(empty_w,empty_r): lag[wp]=(rp-wp)%PERIOD or PERIOD
        recycle(lag);profiles.append(lag)
    if any(x is None for x in assignment): raise ValueError('Unassigned exceptional lift')
    return profiles,assignment


def block_ram_layout(depths):
    # A native RAMB36E2 in TDP x18 holds two independent streams with
    # 2048 total addresses. RAMB18E2 in TDP x18 has 1024 addresses.
    small = sorted((d,i) for i,d in depths.items() if d<=1024)
    large = sorted(((d,i) for i,d in depths.items() if d>1024),reverse=True)
    layout = []
    for depth,i in large:
        if depth>2048: raise ValueError('Posterior lifetime exceeds the RAMB36 depth')
        bank = [[i,0,depth]]
        j = bisect_right(small,(2048-depth,float('inf')))-1
        if j>=0:
            other,k = small.pop(j)
            bank.append([k,depth,other])
        layout.append(dict(primitive='RAMB36E2',ports=bank))
    while small:
        depth,i = small.pop()
        bank = [[i,0,depth]]
        if small and small[0][0]+depth<=1024:
            other,k = small.pop(0)
            bank.append([k,depth,other])
        layout.append(dict(primitive='RAMB18E2',ports=bank))
    return layout


def main():
    fields, spill = graph_paths()
    ultra,taken = common_addresses(fields)
    extra, assignment = exceptional_ports(spill)
    profiles = {i:f['lag'] for i,f in enumerate(fields) if i not in taken}
    profiles.update({len(fields)+j:lag for j,lag in enumerate(extra)})
    blocks = block_ram_layout({i:recycle(lag)[0] for i,lag in profiles.items()})
    seen = set(taken)
    for bank in blocks:
        stop = 0
        for i,base,depth in bank['ports']:
            if i in seen or base<stop or depth!=recycle(profiles[i])[0]: raise ValueError('Colliding BRAM address ranges')
            stop = base+depth
            seen.add(i)
        if stop>(1024 if bank['primitive']=='RAMB18E2' else 2048): raise ValueError('Illegal hard RAM geometry')
    if seen!=set(range(len(fields)+len(extra))): raise ValueError('Incomplete physical allocation')
    parts = Counter(b['primitive'] for b in blocks)
    bram = parts['RAMB36E2'] + parts['RAMB18E2']/2
    state_uram = ceil(267*38/72)
    layout = dict(ultra=ultra,blocks=blocks,exceptional=assignment)
    encoded = json.dumps(layout,separators=(',',':')).encode()
    destination = ROOT/'build/wp2-qc-recycling-fabric'
    destination.mkdir(exist_ok=True,parents=True)
    (destination/'layout.json').write_bytes(encoded)
    row=dict(source='Constructive per-clock allocation, frozen QC graph; no synthesized controller area or application throughput in this result',
             graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),layout_sha256=sha256(encoded).hexdigest(),
             source_sha256={p:digest(ROOT/p) for p in ['tools/wp2_qc_recycling_fabric.py','tools/wp2_qc_recycling_ports.py',
                'tools/wp2_qc_segmented_ports.py','tools/wp2_qc_link_banks.py']},
             clocks_per_three_words_per_iteration=PERIOD,word_batch_slots=VISIT//PERIOD,physical_checks=267,
             actual_scalar_edge_updates_per_batch=3*(len(fields)*PERIOD+len(spill)),fixed_18bit_streams=len(fields),
             fourth_lift_transfers=len(spill),fourth_lift_18bit_ports=len(extra),shared_72bit_uram=len(ultra),
             distinct_18bit_fields_in_uram=len(taken),uram_boundary_retime_ff=sum(18*(w+r) for bank in ultra for _,w,r in bank['fields']),
             max_fixed_boundary_delay_clocks=SLACK,bram_primitives=dict(parts),posterior_bram36_equivalent=bram,
             local_check_state_uram=state_uram,known_front_uram=16,known_front_and_backend_bram36=36,
             subtotal_uram=16+state_uram+len(ultra),subtotal_bram36=36+bram,
             limit_uram=280,limit_bram36=560,subtotal_inside_storage_quota=bram+36<=560 and 16+state_uram+len(ultra)<=280,
             excludes='input admission and first-use storage, final hard decisions and early stop, pin selection, address generation, full timing, bounded queue and application delivery')
    write_plan(ROOT/PLAN,row)
    print(json.dumps(row,indent=2))


if __name__=='__main__': main()

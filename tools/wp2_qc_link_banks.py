"""Colour *updates between layer occurrences*, separately constraining readers and writers."""
from collections import Counter,defaultdict
import argparse
import json
import shutil
from common import ROOT,digest


def plan_sources(variant):
    stems={'original':'qc_link','local':'qc_local_link','grouped':'qc_grouped_link','near':'qc_near_link','ordered':'qc_ordered_link'}
    stem=stems[variant]
    tables=[f'rtl/{stem}_{suffix}' for suffix in ('banks.mem','slots.mem','layout.svh')]
    receipt='results/wp2-'+stem.replace('_','-')+'-banks.json'
    extra={'original':[], 'local':['tools/wp2_qc_local_links.py'],
           'grouped':['tools/wp2_qc_bank_groups.py','results/wp2-qc-bank-groups.json'],
           'near':['tools/wp2_qc_bank_groups.py','results/wp2-qc-bank-groups.json','results/wp2-qc-near-bank-assignment.json'],
           'ordered':['tools/wp2_qc_bank_groups.py','results/wp2-qc-ordered-groups.json','results/wp2-qc-ordered-bank-assignment.json']}[variant]
    return tables,receipt,extra


def install_plan(work,variant,links):
    tables,receipt,_=plan_sources(variant)
    canonical=plan_sources('original')[0]
    ledger=json.loads((work/receipt).read_bytes())
    for source,dest,key in zip(tables,canonical,('rom_sha256','slot_rom_sha256','layout_sha256')):
        if digest(work/source)!=ledger[key]: raise ValueError('Different bank plan in '+source)
        if source!=dest: shutil.copyfile(work/source,work/dest)
    codes=[int(s,16) for s in (work/canonical[0]).read_text().splitlines()]
    positions={(row,(code>>26)&255):bank for bank in range(29) for row in range(29)
               if (code:=codes[32*bank+row])>>35}
    if len(positions)!=len(links): raise ValueError('Duplicate or missing layer/column in physical bank ROM')
    for edge in links: edge['bank']=positions[edge['consumer'],edge['column']]
    return ledger


def live_slots(links):
    """Colour circular producer-to-consumer lifetimes in each physical bank."""
    labels=[0]*(29*32);counts=[]
    for bank in range(29):
        edges=[a for a in links if a['bank']==bank]
        live={}
        for a in edges:
            start,end=a['producer'],a['consumer']
            distance=(end-start)%29 or 29
            # Keep both endpoint layers live. For a narrow lifted engine a
            # later group can still need a value after an earlier group wrote.
            live[start]={(start+i)%29 for i in range(distance+1)}
        neighbours={i:{j for j in live if i!=j and live[i]&live[j]} for i in live}
        assigned={}
        while len(assigned)<len(live):
            def priority(i):
                return len({assigned[j] for j in neighbours[i] if j in assigned}),len(neighbours[i]),-i
            i=max((v for v in live if v not in assigned),key=priority)
            used={assigned[j] for j in neighbours[i] if j in assigned}
            assigned[i]=next(k for k in range(29) if k not in used)
        for layer in range(29):
            active=[assigned[i] for i in live if layer in live[i]]
            if len(active)!=len(set(active)): raise ValueError('Aliased live posterior values')
        for i,slot in assigned.items(): labels[bank*32+i]=slot
        counts.append(max(assigned.values())+1)
    return labels,counts


def allocation():
    path=ROOT/"results/wp2-qc-base.txt"
    rows=[[tuple(map(int,t.split(":"))) for t in line.split()] for line in path.read_text().splitlines()
          if line and not line.startswith("#")]
    links=[];occurrences=defaultdict(list)
    for r,row in enumerate(rows):
        for e,(col,s) in enumerate(row): occurrences[col].append((r,e,s))
    for col,occ in occurrences.items():
        for i,(dst,de,ds) in enumerate(occ):
            src,se,ss=occ[i-1]
            links.append((src,dst,col,se,de,(ds-ss)%256))
    # Reserve the last comparator for the 18 degree-29 rows. Use low-width
    # links in this partial matching, which leaves a regular 28-colour graph.
    def matching(pool,required):
        neighbours={r:[] for r in required}
        for i in sorted(pool):
            src,dst,*_=links[i]
            if src in neighbours and dst in neighbours: neighbours[src].append(i)
        match={}
        def augment(src,seen):
            for i in neighbours[src]:
                dst=links[i][1]
                if dst in seen: continue
                seen.add(dst)
                if dst not in match or augment(links[match[dst]][0],seen):
                    match[dst]=i
                    return True
            return False
        if not all(augment(src,set()) for src in sorted(required,key=lambda r:len(neighbours[r]))):
            raise ValueError("No matching covering all required layer addresses")
        return set(match.values())

    high={i for i,edge in enumerate(links) if len(occurrences[edge[2]])==5}
    low=set(range(len(links)))-high
    partial=matching(low,[r for r,row in enumerate(rows) if len(row)==29])
    low-=partial
    # Complete the subgraph containing every seven-bit edge to a regular
    # degree. Maximum flow chooses the low-width links needed to fill it.
    R=len(rows);n=2*R+2;source=2*R;sink=source+1
    high_out=Counter(links[i][0] for i in high);high_in=Counter(links[i][1] for i in high)
    width_banks=max(max(high_out.values()),max(high_in.values()))
    residual=[[0]*n for _ in range(n)]
    for r in range(R):
        residual[source][r]=width_banks-high_out[r]
        residual[R+r][sink]=width_banks-high_in[r]
    pairs=defaultdict(list)
    for i in sorted(low):
        a,b=links[i][:2];pairs[a,b].append(i);residual[a][R+b]+=1
    while any(residual[source]):
        queue=[source];parent={source:source}
        for u in queue:
            if sink in parent: break
            for v,capacity in enumerate(residual[u]):
                if capacity and v not in parent: parent[v]=u;queue.append(v)
        if sink not in parent: raise ValueError("Insufficient low-width edges to balance wide banks")
        v=sink
        while v!=source:
            u=parent[v];residual[u][v]-=1;residual[v][u]+=1;v=u
    wide=set(high)
    for (a,b),ids in pairs.items(): wide.update(ids[:len(ids)-residual[a][R+b]])
    narrow=(low|high)-wide
    assigned={i:28 for i in partial}
    for colour in range(28):
        pool=wide if colour<width_banks else narrow
        edges=matching(pool,range(R));pool-=edges
        assigned.update({i:colour for i in edges})
    if len(assigned)!=830: raise ValueError("Incomplete lift")
    entries=[dict(producer=r,consumer=t,column=c,write_edge=e,read_edge=f,shift=d,bank=assigned[i])
             for i,(r,t,c,e,f,d) in enumerate(links)]
    for layer,row in enumerate(rows):
        for direction in ("producer","consumer"):
            used=[x["bank"] for x in entries if x[direction]==layer]
            if sorted(used)!=list(range(len(row))): raise ValueError("Conflicting physical ports")
    return rows,entries


def main(local=False,grouped=False,near=False,ordered=False):
    rows,links=allocation()
    stem='qc_link'
    if local:
        from wp2_qc_local_links import recolour
        links=recolour(links);stem='qc_local_link'
    if grouped or near or ordered:
        from wp2_qc_bank_groups import colour
        links=colour(links,near or ordered,ordered);stem='qc_ordered_link' if ordered else 'qc_near_link' if near else 'qc_grouped_link'
    colour_at={(a["consumer"],a["read_edge"]):a["bank"] for a in links}
    # Each write goes to the producing layer's slot. Its reader uses that
    # slot on the next occurrence, including the wrap between two passes.
    table=[0]*(29*32)
    for r,row in enumerate(rows):
        for b in range(len(row)):
            rd=next(a for a in links if a["consumer"]==r and a["bank"]==b)
            wr=next(a for a in links if a["producer"]==r and a["bank"]==b)
            first=not any(col==rd["column"] for prev in rows[:r] for col,_ in prev)
            # Valid, first use, channel column, absolute shift, relative
            # shift, predecessor row, and producing comparator index.
            table[32*b+r]=(1<<35)|(int(first)<<34)|(rd["column"]<<26)|(row[rd["read_edge"]][1]<<18)|(rd["shift"]<<10)|(rd["producer"]<<5)|colour_at[r,wr["write_edge"]]
    out=ROOT/f"rtl/{stem}_banks.mem"
    out.write_bytes("".join(f"{v:09x}\n" for v in table).encode())
    slots,counts=live_slots(links)
    slot_rom=ROOT/f"rtl/{stem}_slots.mem"
    slot_rom.write_bytes("".join(f"{v:02x}\n" for v in slots).encode())
    shadow={};writes=reads=0
    for iteration in range(3):
        for r,row in enumerate(rows):
            for b in range(len(row)):
                code=table[32*b+r];col=(code>>26)&255
                off=(code>>10)&255;prev=(code>>5)&31;absolute=(code>>18)&255
                if iteration or not (code>>34)&1:
                    found=shadow[b,slots[32*b+prev]]
                    if found!=(col,(absolute-off)%256): raise ValueError("Wrong forwarded variable")
                    reads+=256
            for b in range(len(row)):
                code=table[32*b+r];source=table[32*(code&31)+r]
                shadow[b,slots[32*b+r]]=((source>>26)&255,(source>>18)&255);writes+=256
    degrees=Counter(c for row in rows for c,_ in row)
    widths=[max((7*(degrees[a["column"]]+1)).bit_length()+1 for a in links if a["bank"]==b) for b in range(29)]
    # Only the first occurrence reads the received channel column. The final
    # occurrence's physical input index also identifies its updated hard sign.
    first=[min((a for a in links if a["column"]==c),key=lambda a:a["consumer"])["bank"] for c in range(256)]
    last=[max((a for a in links if a["column"]==c),key=lambda a:a["consumer"])["bank"] for c in range(256)]
    load_slots=Counter();channel_slots=[]
    for col,b in enumerate(first):
        key=(b,col%2);channel_slots.append(load_slots[key]);load_slots[key]+=1
    head=[f"localparam [86:0] QC_LINK_WIDTHS=87'h{sum(w<<(3*i) for i,w in enumerate(widths)):x};"]
    choices=[{table[32*b+r]&31 for r in range(29) if table[32*b+r]>>35} for b in range(29)]
    for name,values in (("qc_link_first_bank",first),("qc_link_load_slot",channel_slots),("qc_link_last_bank",last),
                        ("qc_link_slots",counts),
                        ("qc_link_write_mask",[sum(1<<c for c in opt) for opt in choices]),
                        ("qc_link_load_count",[load_slots[b,p] for b in range(29) for p in range(2)])):
        head.extend([f"function automatic integer {name}(input integer index);","    case(index)"])
        head.extend(f"        {i}: {name}={v};" for i,v in enumerate(values))
        head.extend([f"        default: {name}=0;","    endcase","endfunction"])
    header=ROOT/f"rtl/{stem}_layout.svh"
    header.write_bytes(("\n".join(head)+"\n").encode())
    receipt=dict(source="Graph construction and three passes of producer/consumer tag and lift checking",
                 old_column_colours=36,link_colours=29,real_links=len(links),natural_bit_writes=writes,
                 forwarded_bit_reads=reads,read_conflicts=0,write_conflicts=0,bank_widths=widths,
                 posterior_slots_per_bank=counts,uncompacted_valid_producer_slots=len(links),compacted_slots=sum(counts),
                 write_choices_per_bank=[len(c) for c in choices],variable_transfers_between_banks=sum((table[32*b+r]&31)!=b for r,row in enumerate(rows) for b in range(len(row))),
                 slot_rom_sha256=digest(slot_rom),frozen_graph_sha256=digest(ROOT/"results/wp2-qc-base.txt"),
                 rom_sha256=digest(out),layout_sha256=digest(header))
    if local: receipt['local_colour_sha256']=digest(ROOT/'tools/wp2_qc_local_links.py')
    if grouped or near: receipt['column_partition_sha256']=digest(ROOT/'results/wp2-qc-bank-groups.json')
    if near: receipt['bank_assignment_sha256']=digest(ROOT/'results/wp2-qc-near-bank-assignment.json')
    if ordered:
        receipt['column_partition_sha256']=digest(ROOT/'results/wp2-qc-ordered-groups.json')
        receipt['bank_assignment_sha256']=digest(ROOT/'results/wp2-qc-ordered-bank-assignment.json')
    result_name=plan_sources('ordered' if ordered else 'near' if near else 'grouped' if grouped else 'local' if local else 'original')[1]
    (ROOT/result_name).write_bytes((json.dumps(receipt,indent=2)+"\n").encode())
    print(receipt,flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);variants=p.add_mutually_exclusive_group()
    variants.add_argument('--local',action='store_true');variants.add_argument('--grouped',action='store_true')
    variants.add_argument('--near',action='store_true');variants.add_argument('--ordered',action='store_true')
    args=p.parse_args();main(args.local,args.grouped,args.near,args.ordered)

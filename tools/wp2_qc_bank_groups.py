"""Keep each QC variable in a fixed subset of banks for all of its layer visits."""
import json
import argparse
from collections import Counter
from common import ROOT, digest
from wp2_qc_link_banks import allocation


CERTIFICATE = ROOT/'results/wp2-qc-bank-groups.json'
NEAR_CERTIFICATE = ROOT/'results/wp2-qc-near-bank-assignment.json'
ORDERED_GROUPS = ROOT/'results/wp2-qc-ordered-groups.json'
ORDERED_ASSIGNMENT = ROOT/'results/wp2-qc-ordered-bank-assignment.json'


def ordered_groups():
    rows,_=allocation()
    positions={c:[e for row in rows for e,(col,_) in enumerate(row) if col==c] for c in range(256)}
    # A cut between operand positions is free when no variable ever crosses it.
    ends=[i for i in range(1,29) if all(not min(v)<i<=max(v) for v in positions.values())]+[29]
    groups=[];first=0
    for stop in ends:
        columns=[c for c,edges in positions.items() if first<=min(edges)<stop]
        groups.append(dict(first=first,width=stop-first,columns=columns));first=stop
    histogram=Counter(max(edges)-min(edges) for edges in positions.values())
    record=dict(source='Maximal cuts with no variable crossing in the frozen row operand order',
                graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),operand_span_histogram=histogram,groups=groups)
    ORDERED_GROUPS.write_bytes((json.dumps(record,indent=2)+'\n').encode())


def matching(links, pool, vertices):
    outgoing = {r: [] for r in vertices}
    for i in sorted(pool):
        a = links[i]
        if a['producer'] in outgoing and a['consumer'] in outgoing:
            outgoing[a['producer']].append(i)
    assigned = {}
    def augment(row, seen):
        for i in outgoing[row]:
            endpoint = links[i]['consumer']
            if endpoint in seen: continue
            seen.add(endpoint)
            if endpoint not in assigned or augment(links[assigned[endpoint]]['producer'],seen):
                assigned[endpoint] = i
                return True
        return False
    if not all(augment(r,set()) for r in sorted(vertices,key=lambda r:len(outgoing[r]))):
        raise ValueError('Incomplete matching in a physical bank group')
    return set(assigned.values())


def colour(links,near=False,ordered=False):
    group_file=ORDERED_GROUPS if ordered else CERTIFICATE
    assignment_file=ORDERED_ASSIGNMENT if ordered else NEAR_CERTIFICATE
    groups=json.loads(group_file.read_bytes())['groups']
    result=[dict(a) for a in links]
    counts=Counter(a['producer'] for a in links)
    full={r for r in range(29) if counts[r]==29}
    all_columns=[col for group in groups for col in group['columns']]
    if sorted(all_columns)!=list(range(256)) or sum(g['width'] for g in groups)!=29:
        raise ValueError('Incomplete bank partition')
    for group in groups:
        columns=set(group['columns']); start=group['first']; stop=start+group['width']
        pool={i for i,a in enumerate(links) if a['column'] in columns}
        for bank in reversed(range(start,stop)):
            chosen=matching(links,pool,full if bank==28 else set(range(29)))
            for i in chosen: result[i]['bank']=bank
            pool-=chosen
        if pool: raise ValueError('Unassigned physical link')
    if near:
        saved=json.loads(assignment_file.read_bytes())
        if saved['groups_sha256']!=digest(group_file) or saved['graph_sha256']!=digest(ROOT/'results/wp2-qc-base.txt'):
            raise ValueError('Neighbour assignment does not match the frozen graph and partition')
        groups_by_col={c:g for g in groups for c in g['columns']}
        if len(saved['banks'])!=len(result): raise ValueError('Wrong edge count in bank assignment')
        for a,b in zip(result,saved['banks']):
            group=groups_by_col[a['column']]
            if not group['first']<=b<group['first']+group['width']: raise ValueError('Transfer escaped bank group')
            a['bank']=b
    for direction in ('producer','consumer'):
        for r in range(29):
            ports=sorted(a['bank'] for a in result if a[direction]==r)
            if ports!=list(range(counts[r])): raise ValueError('Bank port collision')
    return result


def nearby(ordered=False):
    from ortools.sat.python import cp_model
    rows,original=allocation()
    if ordered: ordered_groups()
    group_file=ORDERED_GROUPS if ordered else CERTIFICATE
    assignment_file=ORDERED_ASSIGNMENT if ordered else NEAR_CERTIFICATE
    edges=colour(original,ordered=ordered)
    groups=json.loads(group_file.read_bytes())['groups']
    if ordered:
        from ortools.graph.python import linear_sum_assignment
        # A row's natural operand numbers are already close across visits.
        # Use that fact to seed the legal pair matching before reducing mux fan-in.
        for group in groups:
            pool={i for i,a in enumerate(edges) if a['column'] in group['columns']}
            for bank_number in reversed(range(group['first'],group['first']+group['width'])):
                vertices={r:i for i,r in enumerate(r for r,row in enumerate(rows) if bank_number<len(row))}
                assignment=linear_sum_assignment.SimpleLinearSumAssignment();arc={}
                for i in sorted(pool):
                    a=edges[i];src,dst=a['producer'],a['consumer']
                    if src not in vertices or dst not in vertices: continue
                    cost=abs(a['write_edge']-bank_number)+abs(a['read_edge']-bank_number)
                    pair=(vertices[src],vertices[dst])
                    if pair not in arc or (cost,i)<arc[pair]: arc[pair]=(cost,i)
                for (src,dst),(cost,i) in arc.items(): assignment.add_arc_with_cost(src,dst,cost)
                if assignment.solve()!=assignment.OPTIMAL: raise ValueError('Infeasible ordered bank matching')
                for src in vertices.values():
                    chosen=arc[src,assignment.right_mate(src)][1]
                    edges[chosen]['bank']=bank_number;pool.remove(chosen)
            if pool: raise ValueError('Unmatched ordered bank links')
    before={(a['consumer'],a['column']):i for i,a in enumerate(edges)}
    studies=[]
    for group in groups:
        start=group['first'];width=group['width']
        ids=[i for i,a in enumerate(edges) if start<=a['bank']<start+width]
        if width<=2: continue
        # The same column always stays inside its permanent group. Minimize
        # the number of distinct hard-wired feedback inputs before move count.
        model=cp_model.CpModel()
        bank={i:model.new_int_var(0,width-1,f'b{i}') for i in ids}
        active={(out,src):model.new_bool_var(f'u{out}_{src}') for out in range(width) for src in range(width)}
        for i in ids: model.add_hint(bank[i],edges[i]['bank']-start)
        for side in ('producer','consumer'):
            for r,row in enumerate(rows):
                occupied=[bank[i] for i in ids if edges[i][side]==r]
                model.add_all_different(occupied)
                if len(row)==28 and start+width==29:
                    for b in occupied: model.add(b<width-1)
        changed=[]
        for i in ids:
            j=before[edges[i]['producer'],edges[i]['column']]
            a,b=bank[i],bank[j]
            moved=model.new_bool_var(f'm{i}')
            model.add(a!=b).only_enforce_if(moved);model.add(a==b).only_enforce_if(moved.negated())
            changed.append(moved)
            position=model.new_int_var(0,width*width-1,f's{i}')
            model.add(position==width*a+b)
            model.add_element(position,list(active.values()),1)
        maximum=model.new_int_var(1,width,'largest_mux')
        for out in range(width):
            model.add(sum(active[out,src] for src in range(width))<=maximum)
        # A known legal schedule is the initial upper bound. Give the solver
        # its entire feasible solution, including auxiliary wiring selectors.
        used=set()
        for i in ids:
            j=before[edges[i]['producer'],edges[i]['column']]
            used.add((edges[i]['bank']-start,edges[j]['bank']-start))
        for pair,flag in active.items(): model.add_hint(flag,int(pair in used))
        model.minimize((len(ids)+1)*((width*width+1)*maximum+sum(active.values()))+sum(changed))
        solver=cp_model.CpSolver()
        solver.parameters.num_search_workers=3;solver.parameters.max_time_in_seconds=24
        solver.parameters.random_seed=359+start
        status=solver.solve(model);original_score=(max(sum(out==i for out,src in used) for i in range(width)),len(used))
        stats=dict(group=start,width=width,before=original_score,status=solver.status_name(status))
        if status in (cp_model.FEASIBLE,cp_model.OPTIMAL):
            pairs={(solver.value(bank[i]),solver.value(bank[before[edges[i]['producer'],edges[i]['column']]])) for i in ids}
            score=(max(sum(out==i for out,src in pairs) for i in range(width)),len(pairs))
            if score<=original_score:
                for i in ids: edges[i]['bank']=start+solver.value(bank[i])
            stats['candidate']=score
        studies.append(stats);print(stats,flush=True)
    saved=dict(source='Finite SAT search over conflict-free physical links inside permanent bank groups',
               graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),groups_sha256=digest(group_file),
               banks=[a['bank'] for a in edges],group_search=studies)
    assignment_file.write_bytes((json.dumps(saved,indent=2)+'\n').encode())
    colour(original,near=True,ordered=ordered)


def search():
    # This optional search only generates the certificate. Simulation and
    # synthesis consume the checked-in bank/column lists and require no solver.
    import ortools
    from ortools.sat.python import cp_model
    rows, links=allocation()
    cols=[{col for col,_ in row} for row in rows]
    degrees=Counter(a['column'] for a in links)
    full={r for r in range(29) if len(cols[r])==29}
    groups=[];attempts=[]

    def split(columns,start,width,left,keep_high=False):
        model=cp_model.CpModel()
        keep={c:model.new_bool_var(f'left_{c}') for c in sorted(columns)}
        for row in cols:
            model.add(sum(keep[c] for c in sorted(columns & row))==left)
        if keep_high:
            for c in columns:
                if degrees[c]==5: model.add(keep[c]==1)
        if start+width==29:
            # Bank 28 is disabled in the 28-edge layers. Keep a real matching
            # for the remaining full layers inside the right-hand partition.
            possible=[a for a in links if a['column'] in columns and a['producer'] in full and a['consumer'] in full]
            pick=[model.new_bool_var(f'partial_{i}') for i in range(len(possible))]
            for flag,a in zip(pick,possible): model.add(flag+keep[a['column']]<=1)
            for r in sorted(full):
                for side in ('producer','consumer'):
                    model.add(sum(flag for flag,a in zip(pick,possible) if a[side]==r)==1)
        solver=cp_model.CpSolver()
        solver.parameters.max_time_in_seconds=45 if keep_high else 4
        solver.parameters.num_search_workers=4
        solver.parameters.random_seed=29117+start+width
        status=solver.solve(model)
        attempts.append([start,width,left,solver.status_name(status)])
        if status not in (cp_model.OPTIMAL,cp_model.FEASIBLE): return None
        return {c for c in columns if solver.value(keep[c])}

    def reduce(columns,start,width):
        if width>1:
            options=sorted(range(1,width),key=lambda n:abs(2*n-width))
            for left in options:
                selected=split(columns,start,width,left)
                if selected is not None:
                    reduce(selected,start,left);reduce(columns-selected,start+left,width-left)
                    return
        groups.append(dict(first=start,width=width,columns=sorted(columns)))

    all_columns=set(range(256))
    high=split(all_columns,0,29,12,True)
    if high is None: raise RuntimeError('No 12-bank high-degree partition found within the search budget')
    reduce(high,0,12);reduce(all_columns-high,12,17)
    record=dict(source='Constrained column partition of the frozen base matrix; startup inputs are independent of channel data',
                solver='OR-Tools CP-SAT '+ortools.__version__,graph_sha256=digest(ROOT/'results/wp2-qc-base.txt'),
                groups=groups,solves=attempts)
    CERTIFICATE.write_bytes((json.dumps(record,indent=2)+'\n').encode())
    colour(links)
    print('Physical bank group widths:',[g['width'] for g in groups],flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);variant=p.add_mutually_exclusive_group()
    variant.add_argument('--near',action='store_true');variant.add_argument('--ordered',action='store_true')
    args=p.parse_args()
    if args.near or args.ordered: nearby(args.ordered)
    else: search()

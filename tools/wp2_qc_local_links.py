"""Assign legal local writeback ports while retaining the existing 12/16/1 width partition."""
from collections import Counter,defaultdict,deque
import random


def preferred_columns(edges, palette, seed, high=()):
    # A column should keep its operand bank on its following occurrence.
    # Temporary conflicts are permitted here. The bipartite repair below is exact.
    neighbours=defaultdict(set)
    for side in ('producer','consumer'):
        by_row=defaultdict(set)
        for a in edges: by_row[a[side]].add(a['column'])
        for nodes in by_row.values():
            for v in nodes: neighbours[v].update(nodes-{v})
    rng=random.Random(seed);colours={};k=len(palette)
    allowed={v:range(min(12,k) if v in high else k) for v in neighbours}
    for v in sorted(neighbours,key=lambda v:(-len(neighbours[v]),v)):
        counts=[0]*k
        for w in neighbours[v]:
            if w in colours: counts[colours[w]]+=1
        colours[v]=min(allowed[v],key=lambda c:counts[c])
    counts={v:[0]*k for v in colours};tabu={v:[0]*k for v in colours}
    for v in colours:
        for w in neighbours[v]: counts[v][colours[w]]+=1
    score=sum(counts[v][c] for v,c in colours.items())//2;best=score;saved=colours.copy()
    for step in range(1,30001):
        if not best: break
        move=None;delta=999;ties=bad=0
        for v,c in colours.items():
            old=counts[v][c]
            if not old: continue
            bad+=1
            for n in allowed[v]:
                cost=counts[v][n]
                d=cost-old
                if n==c or d>delta or (tabu[v][n]>step and score+d>=best): continue
                if d<delta: delta=d;ties=0
                ties+=1
                if rng.randrange(ties)==0: move=(v,n)
        if move is None: break
        v,n=move;c=colours[v];tabu[v][c]=step+4+rng.randrange(9)+bad//2
        for w in neighbours[v]: counts[w][c]-=1;counts[w][n]+=1
        colours[v]=n;score+=delta
        if score<best: best=score;saved=colours.copy()
    return {v:palette[c] for v,c in saved.items()}


def select_links(links,ids,needs_out,needs_in,cost):
    # Minimum-cost integral flow selects real links. Parallel arcs are distinct
    # columns and retain their identities through residual augmentations.
    graph=[[] for _ in range(60)];handles={}
    def arc(u,v,cap,price):
        a=[v,len(graph[v]),cap,price];b=[u,len(graph[u]),0,-price]
        graph[u].append(a);graph[v].append(b);return a
    for r in range(29):
        arc(58,r,needs_out[r],0);arc(29+r,59,needs_in[r],0)
    for i in sorted(ids):
        a=links[i];handles[i]=arc(a['producer'],29+a['consumer'],1,cost(i))
    for _ in range(sum(needs_out)):
        distance=[999]*60;distance[58]=0;prev=[None]*60;queue=deque([58]);in_queue={58}
        while queue:
            u=queue.popleft();in_queue.discard(u)
            for n,(v,reverse,cap,price) in enumerate(graph[u]):
                if cap and distance[u]+price<distance[v]:
                    distance[v]=distance[u]+price;prev[v]=(u,n)
                    if v not in in_queue: queue.append(v);in_queue.add(v)
        if prev[59] is None: raise ValueError('No legal local bank allocation')
        v=59
        while v!=58:
            u,n=prev[v];edge=graph[u][n];edge[2]-=1;graph[v][edge[1]][2]+=1;v=u
    return {i for i,h in handles.items() if h[2]==0}


def recolour(links):
    out=[dict(a) for a in links]
    degrees=Counter(a['column'] for a in links);high={v for v,n in degrees.items() if n==5}
    desired=preferred_columns(links,list(range(29)),68131,high)
    all_ids=set(range(len(links)));high_ids={i for i in all_ids if links[i]['column'] in high}
    need=[int(sum(a['producer']==r for a in links)==29) for r in range(29)]
    partial=select_links(links,all_ids-high_ids,need,need,lambda i:int(desired[links[i]['column']]!=28))
    gaps=[[12-sum(links[i][side]==r for i in high_ids) for r in range(29)] for side in ('producer','consumer')]
    wide=high_ids|select_links(links,all_ids-high_ids-partial,*gaps,lambda i:int(desired[links[i]['column']]>=12))
    for i in partial: out[i]['bank']=28
    for palette in (list(range(12)),list(range(12,28))):
        ids=sorted(wide if palette[0]==0 else all_ids-wide-partial)
        fallback=preferred_columns([links[i] for i in ids],palette,68131+palette[0])
        ends={i:(links[i]['producer'],29+links[i]['consumer']) for i in ids}
        wanted={}
        for i in ids:
            column=links[i]['column']
            wanted[i]=desired[column] if desired[column] in palette else fallback[column]
        at=[{} for _ in range(58)];assigned={}
        def bind(i,c):
            u,v=ends[i];at[u][c]=at[v][c]=i;assigned[i]=c
        for i in ids:
            a,b=ends[i];c=wanted[i]
            if c not in at[a] and c not in at[b]: bind(i,c)
        for i in ids:
            if i in assigned: continue
            a,b=ends[i];left=set(palette)-at[a].keys();right=set(palette)-at[b].keys()
            shared=left&right
            if shared:
                bind(i,min(shared,key=lambda c:(c!=wanted[i],c)));continue
            choices=[]
            for alpha in sorted(left):
                for beta in sorted(right):
                    node=a;colour=beta;path=[];delta=(beta!=wanted[i])
                    while colour in at[node]:
                        edge=at[node][colour];u,v=ends[edge]
                        new=alpha if colour==beta else beta
                        delta+=(new!=wanted[edge])-(colour!=wanted[edge]);path.append((edge,new))
                        node=v if node==u else u;colour=new
                    if node==b: raise ValueError('Unexpected end of alternating bipartite path')
                    choices.append((delta,len(path),beta,path))
            _,_,c,path=min(choices)
            for edge,_ in path:
                u,v=ends[edge];old=assigned[edge];del at[u][old],at[v][old]
            for edge,new in path: bind(edge,new)
            bind(i,c)
        for i,c in assigned.items(): out[i]['bank']=c
    for r in range(29):
        for side in ('producer','consumer'):
            taken=[a['bank'] for a in out if a[side]==r]
            if sorted(taken)!=list(range(len(taken))): raise ValueError('Local colouring conflicts')
    return out

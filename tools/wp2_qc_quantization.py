"""Independently check integer NMS, posterior clipping and the captured seventh-pass word."""
import json
from statistics import NormalDist
import subprocess
from common import ROOT,digest
from wp2_compare import build


def independent(row_graph, sample, clip):
    # Reconstruct check-to-variable extrinsics individually. Rank distinct
    # edge instances, including ties, independently of the C++ two-min update.
    post=[b if b<128 else b-256 for b in sample]
    messages=[[0]*len(edges) for edges in row_graph]
    for turn in range(8):
        if turn==7 or not any(sum(post[v]<0 for v in edges)%2 for edges in row_graph):
            return bytes(post[(257*i)%58112]<0 for i in range(58112)),turn
        for addr,edges in enumerate(row_graph):
            old=messages[addr]
            cavities=[post[v]-m for v,m in zip(edges,old)]
            signs=sum(x<0 for x in cavities)%2
            rank=sorted(range(len(edges)),key=lambda i:abs(cavities[i]))[:2]
            smallest,runner=(min(7,(3*min(10,abs(cavities[i]))+2)//4) for i in rank)
            for i,(v,q) in enumerate(zip(edges,cavities)):
                msg=runner if i==rank[0] else smallest
                old[i]=-msg if signs^(q<0) else msg
                total=q+old[i]
                post[v]=max(-15,min(15,total)) if clip else total


def run():
    rows=[[tuple(map(int,v.split(":"))) for v in line.split()]
          for line in (ROOT/"results/wp2-qc-base.txt").read_text().splitlines() if line and not line.startswith("#")]
    graph=[[256*c+(z+s)%256 for c,s in row] for row in rows for z in range(256)]
    driver="tools/wp2_qc_profile.cpp"
    source,root,env,exe=build([driver],driver=driver)
    examples=[]
    for point,clip,seed in ((.016,False,28570723),(.016,True,28570723),(.0165,False,28570723)):
        path=root/f"{point}-{int(clip)}";path.mkdir()
        subprocess.run([str(exe),str(1/NormalDist().inv_cdf(1-point)),str(seed),"7",str(int(clip)),"1","1"],
                       cwd=path,env=env,stderr=subprocess.DEVNULL,check=True)
        raw=(path/"channel.bin").read_bytes();hard=(path/"outer.bin").read_bytes()
        if point==.016 and not clip:
            control=hard;control_raw=raw
        if point==.016 and clip:
            if control_raw!=raw: raise ValueError("Different LLRs across paired precisions")
            differing=[i for i in range(255) if control[58112*i:58112*(i+1)]!=hard[58112*i:58112*(i+1)]]
            idx=differing[0] if differing else 5
        else: idx=5
        got,turn=independent(graph,raw[65536*idx:65536*(idx+1)],clip)
        ref=hard[58112*idx:58112*(idx+1)]
        reference_passes=(path/"ordered.bin").read_bytes()[idx]
        if got!=ref or turn!=reference_passes:
            raise ValueError(f"Independent decoder disagreement {point} clip={clip} w={idx}: "
                             f"{sum(a!=b for a,b in zip(got,ref))} received signs, passes {turn}/{reference_passes}")
        examples.append(dict(target=point,clip=clip,word=idx,passes=turn,inner_hard_bits=len(ref),
                             channel_sha256=digest(path/"channel.bin"),counter_reference=json.loads((path/"qc_bch.json").read_bytes())))
    for a in range(-64,64):
        for b in range(-64,64):
            norm=lambda v:min(7,(3*v+2)//4)
            for limit in (10,15):
                if norm(min(abs(a),abs(b)))!=min(norm(min(abs(a),limit)),norm(min(abs(b),limit))):
                    raise ValueError("Clamp changed normalized minimum")
    out=dict(source="Independent scalar Python min-sum, paired native C++ AWGN and exhaustive signed seven-bit comparator inputs",
             examples=examples,signed_values=128,ordered_pairs=16384,clamps=[10,15],normalized_range=[0,7],
             input_sha256={s:digest(root/s) for s in source},runner_sha256=digest(ROOT/"tools/wp2_qc_quantization.py"))
    (ROOT/"results/wp2-qc-quantization.json").write_bytes((json.dumps(out,indent=2)+"\n").encode())
    print([(e["target"],e["clip"],e["word"],e["passes"]) for e in examples],flush=True)


if __name__=="__main__":
    run()

"""Test a shared-exponent twelve-bit alternative with one rounding per fused rotation/butterfly."""
import json
from itertools import combinations
from common import ROOT,digest
from wp1_precision import corpus,measure
from neon100g.equalizer import clip16
from neon100g.mixed_fft import rounded,twiddle

def four(values,inverse=False):
    a,b,c,d=values
    cross=(1j if inverse else -1j)*(b-d)
    return [a+c+b+d,a-c+cross,a+c-b-d,a-c-cross]

def shifted(r,s):
    return complex(rounded(r.real,s),rounded(r.imag,s))

class BlockFloat:
    def __init__(self,fuse_output=False):
        self.histograms=[{} for _ in range(6)]
        self.fuse_output=fuse_output

    def norm(self,values,fraction,stage):
        if stage==5 and self.fuse_output:
            # The next operation is the original 16-bit business-side quantizer.
            # Keep the final butterfly sum until that single rounding boundary.
            return values,-fraction
        lo=min(min(int(v.real),int(v.imag)) for v in values)
        hi=max(max(int(v.real),int(v.imag)) for v in values)
        # Choose from the live butterfly results. An exponent is shared across both polarizations.
        shift=fraction if lo==hi==0 else max(-8,max(abs(lo),abs(hi)).bit_length()-12)
        while rounded(lo,shift)<-2048 or rounded(hi,shift)>2047:
            shift+=1
        h=self.histograms[stage]
        delta=shift-fraction
        h[delta]=h.get(delta,0)+1
        result=[shifted(v,shift) for v in values]
        return result,delta

    def apply(self,block,coeff):
        a=[]
        for pol in block:
            for j in range(4):
                col=pol[j::4]
                for parity in range(2):
                    a+=four(col[parity::2])
        a,e=self.norm(a,0,0)
        b=[]
        for start in range(0,64,8):
            even=[4096*x for x in a[start:start+4]]
            odd=[x*twiddle((-4*k)%32) for k,x in enumerate(a[start+4:start+8])]
            b.extend(x+y for x,y in zip(even,odd))
            b.extend(x-y for x,y in zip(even,odd))
        b,s=self.norm(b,12,1); e+=s
        f=[0j]*64
        for q in range(2):
            for k in range(8):
                col=[b[q*32+j*8+k]*twiddle((-j*k)%32) for j in range(4)]
                for j,v in enumerate(four(col)):
                    f[q*32+j*8+k]=v
        f,s=self.norm(f,12,2); e+=s
        folded=[sum(f[q*32+h]*coeff[2*p+q][h] for q in range(2) for h in (k,k+16))
                for p in range(2) for k in range(16)]
        folded,s=self.norm(folded,10,3); e+=s
        a=[]
        for p in range(2):
            for j in range(4):
                a+=four(folded[16*p+j:16*p+16:4],True)
        a,s=self.norm(a,0,4); e+=s
        out=[0j]*32
        for p in range(2):
            for k in range(4):
                col=[a[16*p+4*j+k]*twiddle((2*j*k)%32) for j in range(4)]
                for j,v in enumerate(four(col,True)):
                    out[16*p+j*4+k]=v
        out,s=self.norm(out,12,5); e+=s
        return [[clip16(shifted(v,5-e)) for v in out[p*16+8:p*16+16]] for p in range(2)]

class ButterflyFloat(BlockFloat):
    """Share an exponent across a local butterfly or four adjacent matrix bins."""
    @staticmethod
    def aligned(items):
        base=min((e for v,e in items if v),default=0)
        return [v*(1<<(e-base)) if v else 0j for v,e in items],base

    def packet(self,raw,base,fraction,stage):
        values,shift=self.norm(raw,fraction,stage)
        return [(v,base+shift) for v in values]

    def butterfly(self,items,angles,inverse,stage):
        aligned,base=self.aligned(items)
        rotated=[v*twiddle(k%32) for v,k in zip(aligned,angles)]
        return self.packet(four(rotated,inverse),base,12,stage)

    def fft32(self,samples):
        groups=[]
        for j in range(4):
            col=[(v,0) for v in samples[j::4]]
            even,odd=[self.butterfly(col[t::2],[0]*4,False,0) for t in range(2)]
            v,base=self.aligned(even+odd)
            a=[4096*x for x in v[:4]]
            b=[x*twiddle((-4*k)%32) for k,x in enumerate(v[4:])]
            groups.append(self.packet([x+y for x,y in zip(a,b)]+[x-y for x,y in zip(a,b)],base,12,1))
        output=[None]*32
        for k in range(8):
            output[k::8]=self.butterfly([g[k] for g in groups],[-j*k for j in range(4)],False,2)
        return output

    def apply(self,block,coeff):
        freq=[self.fft32(pol) for pol in block]
        output=[]
        for p in range(2):
            raw=[]
            for k in range(16):
                terms=[(freq[q][h][0]*coeff[2*p+q][h],freq[q][h][1])
                       for q in range(2) for h in (k,k+16)]
                aligned,base=self.aligned(terms)
                raw.append((sum(aligned),base))
            folded=[]
            for start in range(0,16,4):
                aligned,base=self.aligned(raw[start:start+4])
                folded+=self.packet(aligned,base,10,3)
            groups=[self.butterfly(folded[j::4],[0]*4,True,4) for j in range(4)]
            time=[None]*16
            for k in range(4):
                time[k::4]=self.butterfly([g[k] for g in groups],[2*j*k for j in range(4)],True,5)
            output.append([clip16(shifted(v,5-e)) for v,e in time[8:]])
        return output

class FixedFused(BlockFloat):
    def __init__(self,shifts):
        super().__init__(fuse_output=True)
        self.shifts=shifts

    def norm(self,values,fraction,stage):
        if stage==5:
            return values,-fraction
        shift=self.shifts[stage]
        out=[shifted(v,fraction+shift) for v in values]
        def clip(x):
            return max(-2048,min(2047,x))
        return [complex(clip(v.real),clip(v.imag)) for v in out],shift

def check_fixed_schedules(cases):
    passing=[]; witnesses=[]
    for separators in combinations(range(10),5):
        bars=(-1,*separators,10)
        shifts=[bars[j+1]-bars[j]-1 for j in range(6)]
        model=FixedFused(shifts)
        for index,(block,coeff,truth) in enumerate(cases):
            pred=model.apply(block,coeff)
            peak=max(max(abs((x-y).real),abs((x-y).imag)) for a,b in zip(pred,truth) for x,y in zip(a,b))
            if peak>2:
                witnesses.append({"shifts":shifts,"first_failing_block":index,"error_lsb":int(peak)})
                break
        else:
            passing.append(shifts)
    return {"tested":len(witnesses)+len(passing),"passing":passing,"witnesses":witnesses}

def main():
    spec,cases=corpus()
    model=BlockFloat()
    result=measure(model.apply,cases)
    local=ButterflyFloat()
    local_result=measure(local.apply,cases)
    fused={}
    for name,kind in (("whole_block",BlockFloat),("local_butterflies",ButterflyFloat)):
        fused[name]=measure(kind(fuse_output=True).apply,cases)
    data={"source":"software only, independently checked against the original causal 16-tap FIR",
          "format":"12-bit block mantissas, live common exponent across both polarizations at six boundaries, twiddle rounding fused with butterfly",
          "new_dp_symbols":spec["symbols_per_backend"],"input_vector_sha256":spec["vector_sha256"]["vectors.txt"],
          "per_stage_exponent_change_histograms":model.histograms,**result,
          "local_exponents":{"format":"one exponent per radix butterfly, four adjacent folded bins per output polarization",
                             "per_stage_exponent_change_histograms":local.histograms,**local_result},
          "fused_final_round_to_16bit_abi":fused,
          "fixed_scaling_fused_butterflies_and_final_abi":check_fixed_schedules(cases),
          "inputs_sha256":{n:digest(ROOT/n) for n in ("tools/wp1_block_float.py","tools/wp1_precision.py","neon100g/mixed_fft.py","sim/vectors.py")}}
    (ROOT/"results/wp1-block-float.json").write_bytes((json.dumps(data,indent=2)+"\n").encode())
    print(result,local_result,fused,flush=True)

if __name__=="__main__":
    main()

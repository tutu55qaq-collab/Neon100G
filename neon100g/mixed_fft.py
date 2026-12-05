"""Radix-4 x 8 forward / radix-4 x 4 inverse fixed-point model for one streaming group."""
from functools import lru_cache
import math
from .equalizer import clip16

def rounded(value, shift):
    """Signed round-to-nearest, ties-to-even, including negative ties."""
    value=int(value)
    if shift<=0:
        return value << -shift
    base,low=divmod(value, 1<<shift)
    half=1<<(shift-1)
    return base+int(low>half or (low==half and base&1))

@lru_cache(None)
def twiddle(k):
    return complex(round(4096*math.cos(k*math.tau/32)),round(4096*math.sin(k*math.tau/32)))

class MixedFDE:
    def __init__(self,width,shifts):
        self.width=width
        self.shifts=tuple(shifts)  # forward DFT4, combine into 8, final DFT4, fold, inverse DFT4, final DFT4
        if len(shifts)!=6 or min(shifts)<0 or sum(shifts)!=5:
            raise ValueError("The overlap-save gain must be exactly 1/32")
        self.clipped=0

    def quant(self,z,shift):
        low=-(1<<(self.width-1)); high=~low
        def part(v):
            n=rounded(v,shift)
            if n<low or n>high:
                self.clipped+=1
                return min(high,max(low,n))
            return n
        return complex(part(z.real),part(z.imag))

    def turn(self,z,k):
        # The 45 degree CSD path represents 181/256 exactly in both models.
        p=z*twiddle(k%32)
        return complex(rounded(p.real,12),rounded(p.imag,12))

    def four(self,values,inverse,shift):
        a,b,c,d=values
        even=a+c; odd=a-c; plus=b+d
        cross=(1j if inverse else -1j)*(b-d)
        return [self.quant(x,shift) for x in (even+plus,odd+cross,even-plus,odd-cross)]

    def forward(self,x):
        a,b,c=self.shifts[:3]
        parts=[]
        for j in range(4):
            col=x[j::4]
            even=self.four(col[::2],False,a)
            odd=self.four(col[1::2],False,a)
            turns=[self.turn(v,-4*k) for k,v in enumerate(odd)]
            parts.append([self.quant(e+r,b) for e,r in zip(even,turns)]+
                         [self.quant(e-r,b) for e,r in zip(even,turns)])
        out=[0j]*32
        for k in range(8):
            out[k::8]=self.four([self.turn(parts[j][k],-j*k) for j in range(4)],False,c)
        return out

    def inverse(self,x):
        parts=[self.four(x[j::4],True,self.shifts[4]) for j in range(4)]
        out=[0j]*16
        for k in range(4):
            out[k::4]=self.four([self.turn(parts[j][k],2*j*k) for j in range(4)],True,self.shifts[5])
        return out

    def apply(self,block,coeff):
        f=[self.forward(x) for x in block]
        out=[]
        for p in range(2):
            folded=[self.quant(sum(f[q][h]*coeff[2*p+q][h] for q in range(2)
                                   for h in (k,k+16)),10+self.shifts[3]) for k in range(16)]
            out.append([clip16(v) for v in self.inverse(folded)[8:]])
        return out

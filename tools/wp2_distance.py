"""Construct two valid product words with an identical quantized observation 18 flips from each."""
from itertools import combinations
import json
from common import ROOT
from wp2_locator import field, multiply


def main():
    tags=[0x10000|(multiply(multiply(x,x),x)<<8)|x for x in field()]+[0x10000]
    seen={}
    for a,b,c in combinations(range(16,120),3):
        syn=tags[a]^tags[b]^tags[c]
        if syn in seen:
            support=sorted((*seen[syn],a,b,c))
            break
        seen[syn]=(a,b,c)
    else:
        raise ValueError("No two weight-three words with equal syndrome")
    assert len(set(support))==6
    def syndrome(positions):
        v=0
        for pos in positions:
            v^=tags[pos]
        return v
    assert syndrome(support)==0
    alternate={(r,c) for r in support for c in support}
    for i in range(256):
        assert syndrome(c for r,c in alternate if r==i)==syndrome(r for r,c in alternate if c==i)==0
    hard={(r,c) for i,r in enumerate(support) for j,c in enumerate(support) if (i+j)%2==0}
    assert len(hard)==len(alternate^hard)==18
    data={"source":"GF(256) construction and exhaustive row/column parity checks of the witness",
          "component_weight_six_systematic_positions":support,"product_weight":len(alternate),
          "observed_negative_llr_positions":sorted(hard),"negative_llr":-7,"all_other_llr":7,
          "distance_to_zero_word":len(hard),"distance_to_alternate_word":len(alternate^hard),
          "distinct_systematic_bits":36,"universal_correction_of_all_weight_18_patterns_possible":False,
          "scope":"Inner code with decoder input restricted to the 4-bit LLR. This does not bound AWGN BER or CRC-undetected BER."}
    (ROOT/"results/wp2-distance-witness.json").write_bytes((json.dumps(data,indent=2)+"\n").encode())
    print(support, len(hard), len(alternate^hard))


if __name__=="__main__":
    main()

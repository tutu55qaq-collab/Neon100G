"""Check the candidate wire budget, independent parity equations, and soft decoder."""
import hashlib
import json
from pathlib import Path
from random import Random
import sys
from fractions import Fraction
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from neon100g import tpc

def independent_checks(encoded):
    # Evaluate both parity-check matrices directly on serialized bits.
    bits=tpc.bit_stream(encoded)
    matrix=[bits[i:i+120] for i in range(0,len(bits),120)]
    for line in matrix+list(zip(*matrix)):
        if sum(line)%2:
            return False
        for bit in range(7):
            if sum(v for i,v in enumerate(line) if i & (1<<bit))%2:
                return False
    return True

def main():
    rng=Random(0x4e454f4e)
    origin=0x100000000
    frames=[tpc.frame_record(origin+i,rng.randbytes(tpc.PAYLOAD)) for i in range(tpc.FRAMES)]
    encoded=tpc.encode_group(frames)
    blocks=[encoded[i:i+tpc.N//8] for i in range(0,len(encoded),tpc.N//8)]
    assert all(independent_checks(block) for block in blocks)
    decoded=[]
    iterations=[]
    before=0
    for i,block in enumerate(blocks):
        bits=tpc.bit_stream(block)
        llrs=[-7 if b else 7 for b in bits]
        if i%3==1:
            positions=[11*120+17]
        elif i%3==2:
            # Two hard errors in each affected row and column, with weak channel evidence.
            positions=[r*120+c for r in (10,51) for c in (12,73)]
        else:
            positions=[]
        for pos in positions:
            llrs[pos]=1 if bits[pos] else -1
        if len(positions)==4:
            assert not tpc.decode_block(llrs,iterations=1,weak_bits=0).code_checks_pass
        before+=len(positions)
        result=tpc.decode_block(llrs)
        if not result.code_checks_pass:
            raise AssertionError(f"Product word {i} failed checks")
        iterations.append(result.iterations)
        decoded.append(result)
    recovered=tpc.split_records(decoded)
    if recovered!=frames or not all(tpc.frame_valid(f) for f in recovered):
        raise AssertionError("Payload, frame sequence, or CRC mismatch")
    altered=bytearray(frames[0])
    altered[8]^=1
    assert not tpc.frame_valid(altered)
    budget=Fraction(3125,100)*tpc.PAYLOAD*8/8448
    clocks_per_word=Fraction(tpc.FRAMES*8448,100*tpc.CODEWORDS)
    component_words=(tpc.COLUMNS.n+tpc.ROWS.n)*4
    report={"source":"software, shortened extended-Hamming product-code candidate",
            "row_n_k":[120,112],"column_n_k":[112,104],"code_n_k":[tpc.N,tpc.K],
            "rate":str(Fraction(tpc.K,tpc.N)),"overhead_vs_information":str(Fraction(tpc.N-tpc.K,tpc.K)),
            "frames":tpc.FRAMES,"frame_symbols":8448,"training_pilot_symbols_reserved":288,
            "coded_bytes_per_frame":4080,"product_words":len(blocks),
            "encoded_bytes":len(encoded),"application_bytes_per_frame":tpc.PAYLOAD,
            "steady_clocks_per_product_word":float(clocks_per_word),
            "component_decodes_per_word_at_four_iterations":component_words,
            "steady_component_decodes_per_clock_at_four_iterations":float(component_words/clocks_per_word),
            "net_gbps_from_integer_budget":float(budget),"compared_application_bits":len(frames)*tpc.PAYLOAD*8,
            "input_hard_errors":before,"output_application_errors":0,"crc_failures":0,
            "crc_negative_control_detected":True,"row_column_iterations":iterations,
            "encoded_stream_sha256":hashlib.sha256(encoded).hexdigest(),
            "inputs_sha256":{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest()
                             for n in ("neon100g/tpc.py","tools/check_tpc.py")}}
    path=ROOT/"results/tpc-software.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
    print(json.dumps(report,indent=2))
if __name__=="__main__":
    main()

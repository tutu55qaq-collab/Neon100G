"""Small deterministic AWGN experiment for the soft-code candidate, without an optical channel."""
import hashlib
import json
import math
from pathlib import Path
from random import Random
from statistics import NormalDist
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from neon100g import tpc

def measure(target,seed):
    rng=Random(seed)
    frames=[tpc.frame_record(0x100000000+i,rng.randbytes(tpc.PAYLOAD)) for i in range(tpc.FRAMES)]
    encoded=tpc.encode_group(frames)
    sigma=1/NormalDist().inv_cdf(1-target)
    decoded=[]
    hard_errors=quantized_errors=ties=0
    # Each Gray QPSK component is a binary AWGN channel with means +/-1.
    # One signed quantizer unit represents two log-likelihood units; zero favors zero.
    for start in range(0,len(encoded),tpc.N//8):
        truth=tpc.bit_stream(encoded[start:start+tpc.N//8])
        llrs=[]
        for bit in truth:
            y=(1-2*bit)+rng.gauss(0,sigma)
            q=tpc.bounded_llr(round(y/(sigma*sigma)))
            hard_errors += (y<0)!=bool(bit)
            quantized_errors += (q<0)!=bool(bit)
            ties += q==0
            llrs.append(q)
        decoded.append(tpc.decode_block(llrs,iterations=4,weak_bits=3))
    recovered=tpc.split_records(decoded)
    app_errors=crc_failures=sequence_errors=accepted=accepted_errors=0
    for i,(out,ref) in enumerate(zip(recovered,frames)):
        errors=sum((a^b).bit_count() for a,b in zip(out[8:-4],ref[8:-4]))
        crc_ok=tpc.frame_valid(out)
        seq_ok=out[:8]==ref[:8]
        first=i*tpc.FRAME_BYTES//(tpc.K//8)
        past=(i+1)*tpc.FRAME_BYTES
        last=(past-1)//(tpc.K//8)
        code_ok=all(word.code_checks_pass for word in decoded[first:last+1])
        app_errors+=errors
        crc_failures+=not crc_ok
        sequence_errors+=not seq_ok
        if code_ok and crc_ok and seq_ok:
            accepted+=1
            accepted_errors+=errors
    return {"target_uncoded_ber":target,"seed":seed,"es_over_n0_db":10*math.log10(1/sigma**2),
            "coded_bits":len(encoded)*8,"hard_errors_before_llr_quantization":hard_errors,
            "hard_ber_before_llr_quantization":hard_errors/(len(encoded)*8),
            "hard_errors_after_llr_quantization":quantized_errors,"zero_llrs":ties,
            "failed_product_words":sum(not d.code_checks_pass for d in decoded),
            "iterations_used":[d.iterations for d in decoded],"crc_failed_frames":crc_failures,
            "sequence_mismatch_frames":sequence_errors,"application_bits_at_known_test_positions":7*tpc.PAYLOAD*8,
            "errors_at_known_application_positions":app_errors,"delivered_frames":accepted,
            "delivered_payload_errors":accepted_errors}

if __name__=="__main__":
    record={"source":"software AWGN experiment; fixed-length seven-frame groups",
            "decoder":"three least-reliable test bits, at most four row/column iterations",
            "operating_points":[measure(0.013,0x130),measure(0.015,0x150),measure(0.016,0x160)],
            "inputs_sha256":{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest()
                             for n in ("neon100g/tpc.py","tools/tpc_channel.py")}}
    dest=ROOT/"results/tpc-awgn.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(record,indent=2)+"\n",encoding="utf8")
    for row in record["operating_points"]:
        print(row["target_uncoded_ber"],row["hard_errors_before_llr_quantization"],
              row["failed_product_words"],row["delivered_frames"],row["errors_at_known_application_positions"])

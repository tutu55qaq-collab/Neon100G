"""Calibrate the CRC-miss counter with fixed link-error controls, separately from AWGN."""
import json
import zlib
from common import ROOT,digest


def classify(tx,rx,fec_ok):
    bits=sum((a^b).bit_count() for a,b in zip(tx[8:-4],rx[8:-4]))
    crc=zlib.crc32(rx[:-4])==int.from_bytes(rx[-4:],"big")
    seq=rx[:8]==tx[:8]
    deliver=bool(fec_ok and crc and seq)
    return {"wrong_payload_bits":bits,"fec_ok":fec_ok,"crc_ok":crc,"sequence_ok":seq,
            "crc_missed_corrupt_payload":bool(bits and crc),"delivered":deliver,
            "delivered_wrong_bits":bits if deliver else 0}


def main():
    path=ROOT/"build/wp2-soft-word-flat-xsim/reference-frames.bin"
    tx=path.read_bytes()[:3536]
    if len(tx)!=3536 or zlib.crc32(tx[:-4])!=int.from_bytes(tx[-4:],"big"):
        raise ValueError("Invalid reference frame")
    one=bytearray(tx); one[24]^=1
    # The fixed 33-bit generator burst has zero syndrome in CRC-32/IEEE.
    burst=bytearray(tx)
    for i,mask in enumerate(bytes.fromhex("41 06 71 db 01")):
        burst[24+i]^=mask
    patterns={"clean":classify(tx,tx,True),"single_payload_flip":classify(tx,one,True),
              "generator_burst_fec_valid":classify(tx,burst,True),
              "generator_burst_fec_rejected":classify(tx,burst,False)}
    assert patterns["clean"]["delivered"] and not patterns["single_payload_flip"]["crc_ok"]
    assert patterns["generator_burst_fec_valid"]["delivered_wrong_bits"]>0
    assert patterns["generator_burst_fec_rejected"]["crc_missed_corrupt_payload"]
    assert not patterns["generator_burst_fec_rejected"]["delivered"]
    out={"source":"Directed terminal software counter calibration, outside the AWGN population",
         "reference_file_sha256":digest(path),"patterns":patterns}
    (ROOT/"results/wp2-crc-controls.json").write_bytes((json.dumps(out,indent=2)+"\n").encode())


if __name__=="__main__":
    main()

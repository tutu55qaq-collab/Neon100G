"""Software candidate for a rate-13/15 soft-decision product code.

Rows use shortened extended Hamming (120,112), columns (112,104).
Position 0 is overall parity. Positions 1,2,4,...,64 are Hamming parity.
Positions beyond the shortened length are zero. Words are serialized by row,
in increasing position order, MSB first in each byte. LLR > 0 favors zero.
"""
from dataclasses import dataclass
import zlib

def bit_stream(data):
    return [(byte>>shift)&1 for byte in data for shift in range(7,-1,-1)]

def as_bytes(bits):
    bits=list(bits)
    if len(bits)%8:
        raise ValueError("Whole bytes required")
    return bytes(sum(bits[i+j]<<(7-j) for j in range(8)) for i in range(0,len(bits),8))

def positions(word):
    while word:
        low=word & -word
        yield low.bit_length()-1
        word ^= low

def int_word(bits):
    return sum(int(value)<<i for i,value in enumerate(bits))

def bounded_llr(value):
    return max(-7,min(7,value))

class Component:
    def __init__(self,n):
        self.n=n
        self.data=tuple(i for i in range(1,n) if i & (i-1))
        self.masks=tuple(sum(1<<i for i in range(n) if i & (1<<j)) for j in range(7))

    def encode(self,bits):
        bits=tuple(bits)
        if len(bits)!=len(self.data) or any(b not in (0,1) for b in bits):
            raise ValueError("Invalid component information")
        word=sum(b<<i for b,i in zip(bits,self.data))
        for j,mask in enumerate(self.masks):
            word |= ((word & mask).bit_count()&1) << (1<<j)
        return word | (word.bit_count()&1)

    def syndrome(self,word):
        return sum(((word & mask).bit_count()&1)<<j for j,mask in enumerate(self.masks))

    def valid(self,word):
        return word.bit_count()%2==0 and self.syndrome(word)==0

    def correct_one(self,word):
        check=self.syndrome(word)
        if word.bit_count()&1:
            return word^(1<<check) if check<self.n else None
        return word if check==0 else None

    def chase(self,llrs,weak_bits=3):
        # Test all subsets of the least reliable positions and retain unique codewords.
        hard=int_word(value<0 for value in llrs)
        weak=sorted(range(self.n),key=lambda i:abs(llrs[i]))[:weak_bits]
        masks=[0]
        for i in weak:
            masks += [m | (1<<i) for m in masks]
        words={self.correct_one(hard^mask) for mask in masks}
        words.discard(None)
        if not words:
            return hard,[0]*self.n
        ranked=sorted((sum(abs(llrs[i]) for i in positions(w^hard)),w) for w in words)
        best_cost,best=ranked[0]
        extrinsic=[]
        for i,current in enumerate(llrs):
            bit=(best>>i)&1
            sign=1-2*bit
            rival=next((cost for cost,w in ranked[1:] if ((w>>i)&1)!=bit),None)
            # With no rival use a finite corroborating vote, not infinite confidence.
            delta=sign*4 if rival is None else sign*(rival-best_cost)-current
            extrinsic.append(bounded_llr(delta))
        return best,extrinsic

ROWS=Component(120)
COLUMNS=Component(112)
K=len(ROWS.data)*len(COLUMNS.data)
N=ROWS.n*COLUMNS.n
PAYLOAD=3524
FRAME_BYTES=PAYLOAD+12
CODEWORDS=17
FRAMES=7

def encode_block(info):
    if len(info)!=K//8:
        raise ValueError("A product information block is 1456 bytes")
    bits=bit_stream(info)
    row_words=[ROWS.encode(bits[i:i+len(ROWS.data)]) for i in range(0,K,len(ROWS.data))]
    col_words=[COLUMNS.encode((w>>c)&1 for w in row_words) for c in range(ROWS.n)]
    return as_bytes((w>>r)&1 for r in range(COLUMNS.n) for w in col_words)

def valid_matrix(matrix):
    return (all(ROWS.valid(int_word(line)) for line in matrix)
            and all(COLUMNS.valid(int_word(line)) for line in zip(*matrix)))

def extract(matrix):
    return as_bytes(matrix[r][c] for r in COLUMNS.data for c in ROWS.data)

@dataclass
class Decode:
    info: bytes
    code_checks_pass: bool
    iterations: int

def decode_block(llrs,iterations=4,weak_bits=3):
    if len(llrs)!=N or any(not isinstance(x,int) or not -7<=x<=7 for x in llrs):
        raise ValueError("Expected 13440 signed symmetric four-bit LLRs in [-7,7]")
    if not 0<=weak_bits<=4 or iterations<0:
        raise ValueError("Unsupported list size or iteration budget")
    channel=[llrs[i:i+ROWS.n] for i in range(0,N,ROWS.n)]
    hard=[[int(v<0) for v in line] for line in channel]
    if valid_matrix(hard):
        return Decode(extract(hard),True,0)
    feedback=[[0]*ROWS.n for _ in range(COLUMNS.n)]
    for iteration in range(1,iterations+1):
        row_extrinsic=[]
        for r,line in enumerate(channel):
            values=[bounded_llr(v+e) for v,e in zip(line,feedback[r])]
            _,ext=ROWS.chase(values,weak_bits)
            row_extrinsic.append(ext)
        for c in range(ROWS.n):
            values=[bounded_llr(channel[r][c]+row_extrinsic[r][c]) for r in range(COLUMNS.n)]
            word,ext=COLUMNS.chase(values,weak_bits)
            for r in range(COLUMNS.n):
                feedback[r][c]=ext[r]
                hard[r][c]=(word>>r)&1
        if valid_matrix(hard):
            return Decode(extract(hard),True,iteration)
    return Decode(extract(hard),False,iterations)

def frame_record(sequence,payload):
    if len(payload)!=PAYLOAD:
        raise ValueError("Expected 3524 application bytes")
    message=sequence.to_bytes(8,"big")+payload
    return message+(zlib.crc32(message)&0xffffffff).to_bytes(4,"big")

def frame_valid(record):
    return (len(record)==FRAME_BYTES and
            zlib.crc32(record[:-4])&0xffffffff==int.from_bytes(record[-4:],"big"))

def encode_group(records):
    if len(records)!=FRAMES or any(len(r)!=FRAME_BYTES for r in records):
        raise ValueError("A gearbox group contains seven complete frame records")
    info=b"".join(records)
    encoded=b"".join(encode_block(info[i:i+K//8]) for i in range(0,len(info),K//8))
    assert len(encoded)==FRAMES*4080==CODEWORDS*(N//8)
    return encoded

def split_records(blocks):
    if len(blocks)!=CODEWORDS:
        raise ValueError("Expected seventeen decoded words")
    info=b"".join(block.info for block in blocks)
    return [info[i:i+FRAME_BYTES] for i in range(0,len(info),FRAME_BYTES)]

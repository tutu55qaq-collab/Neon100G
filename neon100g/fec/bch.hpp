// Binary primitive narrow-sense BCH with designed distance 5 and optional overall parity.
#pragma once
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <vector>

namespace neon {
using Bits = std::vector<uint8_t>;
using Soft = std::vector<int8_t>;
inline int sat(int v) { return std::max(-7,std::min(7,v)); }

class Bch2 {
    int m, period;
    unsigned generator;
    std::vector<int> alpha, logarithm, bit_syndrome, correction;
    int mul(int a,int b) const {
        return a && b ? alpha[(logarithm[a]+logarithm[b])%period] : 0;
    }
    void install(int s,int a,int b) {
        if(correction[s]!=-1) throw std::logic_error("BCH syndrome collision");
        correction[s]=(a+1)|((b+1)<<11);
    }
public:
    int length, redundancy;
    Bch2(int degree,int primitive,bool extension):
        m(degree),period((1<<m)-1),generator(0),alpha(period),logarithm(period+1,-1),
        bit_syndrome(period+int(extension)),correction(1<<(2*m+int(extension)),-1),
        length(period+int(extension)),redundancy(2*m+int(extension)) {
        int e=1;
        for(int i=0;i<period;++i) {
            if(logarithm[e]!=-1) throw std::logic_error("Nonprimitive field polynomial");
            alpha[i]=e; logarithm[e]=i;
            e<<=1; if(e>period) e^=primitive;
        }
        if(e!=1) throw std::logic_error("Field order");
        std::vector<int> poly(1,1);
        for(int root: {1,3}) {
            int k=root;
            do {
                std::vector<int> next(poly.size()+1);
                for(size_t j=0;j<poly.size();++j) {
                    next[j]^=mul(poly[j],alpha[k]); next[j+1]^=poly[j];
                }
                poly.swap(next); k=2*k%period;
            } while(k!=root);
        }
        if(int(poly.size())!=2*m+1) throw std::logic_error("BCH degree");
        for(unsigned j=0;j<poly.size();++j) {
            if(poly[j]>1) throw std::logic_error("Nonbinary generator");
            generator|=unsigned(poly[j])<<j;
        }
        for(int i=0;i<length;++i) {
            int pair=i==period?0:(alpha[i]|alpha[3*i%period]<<m);
            bit_syndrome[i]=extension?((pair<<1)|1):pair;
        }
        install(0,-1,-1);
        for(int i=0;i<length;++i) {
            install(bit_syndrome[i],i,-1);
            for(int j=0;j<i;++j) install(bit_syndrome[i]^bit_syndrome[j],j,i);
        }
    }
    int check_bit(int pos) const { return bit_syndrome[pos]; }
    int locate(int syndrome) const { return correction[syndrome]; }
    int syndrome(const uint8_t* bits,int n) const {
        int s=0;
        for(int i=0;i<n;++i) if(bits[i]) s^=bit_syndrome[i];
        return s;
    }
    // Positions 0..2m-1 contain cyclic parity; a shortened word omits high data bits.
    void encode(uint8_t* bits,int n) const {
        bool ext=length>period;
        if(n<=2*m || n>length || (ext && n!=length)) throw std::invalid_argument("BCH shortened size");
        const int end=n-int(ext);
        unsigned reg=0;
        for(int i=end-1;i>=0;--i) {
            reg=(reg<<1)|(i<2*m?0:bits[i]);
            if(reg&(1u<<(2*m))) reg^=generator;
        }
        for(int i=0;i<2*m;++i) bits[i]=(reg>>i)&1;
        if(ext) {
            int parity=0;
            for(int i=0;i<end;++i) parity^=bits[i];
            bits[end]=uint8_t(parity);
        }
    }
    bool correct(uint8_t* bits,int n) const {
        int v=locate(syndrome(bits,n));
        if(v<0) return false;
        int a=(v&2047)-1,b=(v>>11)-1;
        if(a>=n || b>=n) return false;
        if(a>=0) bits[a]^=1;
        if(b>=0) bits[b]^=1;
        return true;
    }
};
}

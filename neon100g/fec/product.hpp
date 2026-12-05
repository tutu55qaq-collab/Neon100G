#pragma once
#include "bch.hpp"
#include <array>
#include <cstdlib>
#include <limits>

namespace neon {
struct DecodeResult { Bits info; bool valid; int iterations; };

// A Chase test flips at most six unreliable bits, followed by at most two BCH repairs.
struct FlipSet {
    std::array<int,8> positions{};
    int size=0, cost=0;
    void toggle(int x) {
        if(x<0) return;
        for(int k=0;k<size;++k) if(positions[k]==x) {positions[k]=positions[--size];return;}
        positions[size++]=x;
    }
    bool contains(int x) const {
        for(int j=0;j<size;++j) if(positions[j]==x) return true;
        return false;
    }
};

class Product256 {
    Bch2 bch{8,0x11d,true};
    int weak_count, rounds;
    bool damped;
    void chase(const std::array<int,256>& in,std::array<uint8_t,256>& hard,
               std::array<int8_t,256>& ext,int start,int iteration) const {
        int syndrome=0;
        for(int j=0;j<256;++j) {
            hard[j]=in[j]<0;
            if(hard[j]) syndrome^=bch.check_bit(j);
        }
        std::array<int,6> weak{};
        int count=0;
        // Rotate equal-reliability ties by component/iteration; never consult transmitted bits.
        for(int mag=0;mag<=7 && count<weak_count;++mag)
            for(int t=0;t<256 && count<weak_count;++t) {
                int j=(start+t)&255;
                if(std::abs(in[j])==mag) weak[count++]=j;
            }
        std::array<FlipSet,64> candidates;
        int found=0,best=0, best_cost=10000;
        std::array<int,256> flipped_cost; flipped_cost.fill(10000);
        for(int mask=0;mask<(1<<count);++mask) {
            int s=syndrome;
            FlipSet v;
            for(int j=0;j<count;++j) if(mask&(1<<j)) {
                int p=weak[j];v.positions[v.size++]=p;s^=bch.check_bit(p);
            }
            int correction=bch.locate(s);
            if(correction<0) continue;
            v.toggle((correction&2047)-1);v.toggle((correction>>11)-1);
            for(int j=0;j<v.size;++j) v.cost+=std::abs(in[v.positions[j]]);
            for(int j=0;j<v.size;++j) {
                int p=v.positions[j];flipped_cost[p]=std::min(flipped_cost[p],v.cost);
            }
            candidates[found]=v;
            if(v.cost<best_cost) {best_cost=v.cost;best=found;}
            ++found;
        }
        if(!found) {ext.fill(0);return;}
        const auto& winner=candidates[best];
        for(int i=0;i<256;++i) {
            int rival=flipped_cost[i];
            if(winner.contains(i)) {
                hard[i]^=1; rival=10000;
                for(int j=0;j<found;++j)
                    if(candidates[j].cost<rival && !candidates[j].contains(i)) rival=candidates[j].cost;
            }
            int sign=hard[i]?-1:1;
            // Finite extrinsic corroboration for a missing competing codeword.
            int vote=sign*(rival-best_cost)-in[i];
            if(rival==10000) vote=sign*(damped?std::min(4,iteration+1):4);
            else if(damped) vote=(vote+(vote>0?1:-1))/2;
            ext[i]=int8_t(sat(vote));
        }
    }
public:
    static constexpr int K=239*239, N=256*256;
    Product256(int weak=6,int iterations=4,bool use_damping=false):
        weak_count(weak),rounds(iterations),damped(use_damping) {
        if(weak<1 || weak>6 || iterations<1) throw std::invalid_argument("Invalid product schedule");
    }
    bool valid(const Bits& word) const {
        std::array<int,256> columns{};
        for(int r=0;r<256;++r) {
            if(bch.syndrome(word.data()+r*256,256)) return false;
            for(int c=0;c<256;++c) if(word[r*256+c]) columns[c]^=bch.check_bit(r);
        }
        return std::all_of(columns.begin(),columns.end(),[](int s){return s==0;});
    }
    Bits encode(const Bits& info) const {
        if(info.size()!=K) throw std::invalid_argument("Product information length");
        Bits out(N); size_t pos=0;
        for(int r=16;r<255;++r) {
            for(int c=16;c<255;++c) out[r*256+c]=info[pos++];
            bch.encode(out.data()+r*256,256);
        }
        std::array<uint8_t,256> col{};
        for(int c=0;c<256;++c) {
            for(int r=0;r<256;++r) col[r]=out[r*256+c];
            bch.encode(col.data(),256);
            for(int r=0;r<256;++r) out[r*256+c]=col[r];
        }
        if(!valid(out)) throw std::logic_error("Product encoder/parity disagreement");
        return out;
    }
    DecodeResult decode(const Soft& llr) const {
        if(llr.size()!=N) throw std::invalid_argument("Product LLR length");
        Bits out(N);
        for(int i=0;i<N;++i) out[i]=llr[i]<0;
        Soft extrinsic(N);
        std::array<int,256> in;
        std::array<uint8_t,256> hard;
        std::array<int8_t,256> ext;
        int iteration=0;
        bool success=valid(out);
        while(!success && iteration<rounds) {
            for(int dir=0;dir<2;++dir)
                for(int l=0;l<256;++l) {
                    for(int j=0;j<256;++j) {
                        int pos=dir?j*256+l:l*256+j;
                        in[j]=sat(int(llr[pos])+extrinsic[pos]);
                    }
                    chase(in,hard,ext,(53*l+17*iteration+dir*7)&255,iteration);
                    for(int j=0;j<256;++j) {
                        int pos=dir?j*256+l:l*256+j;
                        extrinsic[pos]=ext[j];
                        if(dir) out[pos]=hard[j];
                    }
                }
            ++iteration;success=valid(out);
        }
        Bits info;info.reserve(K);
        for(int r=16;r<255;++r) for(int c=16;c<255;++c) info.push_back(out[r*256+c]);
        return {std::move(info),success,iteration};
    }
};
}

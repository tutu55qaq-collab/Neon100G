#pragma once
#include "bch.hpp"
#include <array>
#include <cstdlib>
#include <limits>

namespace neon {
struct DecodeResult { Bits info; bool valid; int iterations; };
struct IntersectionTrace {
    int rows=0, cols=0;
    bool final_tried=false, final_repaired=false, channel_tried=false, channel_repaired=false;
};

enum class IntersectionMode { none, final_only, final_and_channel };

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
    bool tapered;
    IntersectionMode intersections;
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
        const int width=tapered && iteration>=2 ? (iteration==2?5:3) : weak_count;
        for(int mag=0;mag<=7 && count<width;++mag)
            for(int t=0;t<256 && count<width;++t) {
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
    Product256(int weak=6,int iterations=4,bool use_damping=false,bool taper=false,
               IntersectionMode repair=IntersectionMode::none):
        weak_count(weak),rounds(iterations),damped(use_damping),tapered(taper),intersections(repair) {
        if(weak<1 || weak>6 || iterations<1) throw std::invalid_argument("Invalid product schedule");
    }
    void decode_component(const std::array<int,256>& llr,std::array<uint8_t,256>& hard,
                          std::array<int8_t,256>& feedback,int start,int iteration) const {
        chase(llr,hard,feedback,start,iteration);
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
    // A rectangle is a valid correction iff its syndrome cancels *every* row and column.
    // Testing before the write makes a rejected proposal leave the estimate intact.
    bool rectangle(Bits& word,int& nr,int& nc,bool& tried) const {
        std::array<int,256> rows{},cols{};
        for(int r=0;r<256;++r) for(int c=0;c<256;++c) if(word[256*r+c]) {
            rows[r]^=bch.check_bit(c); cols[c]^=bch.check_bit(r);
        }
        nr=nc=0; int row_tag=0,col_tag=0;
        for(int i=0;i<256;++i) {
            if(rows[i]) {++nr;row_tag^=bch.check_bit(i);}
            if(cols[i]) {++nc;col_tag^=bch.check_bit(i);}
        }
        tried=nr>=3 && nr<=4 && nc>=3 && nc<=4;
        if(!tried) return false;
        for(int i=0;i<256;++i)
            if((rows[i] && rows[i]!=col_tag) || (cols[i] && cols[i]!=row_tag)) return false;
        for(int r=0;r<256;++r) if(rows[r])
            for(int c=0;c<256;++c) if(cols[c]) word[256*r+c]^=1;
        return true;
    }
    DecodeResult decode(const Soft& llr,IntersectionTrace* trace=nullptr,Bits* full_word=nullptr) const {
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
        IntersectionTrace record;
        if(!success && intersections!=IntersectionMode::none) {
            success=rectangle(out,record.rows,record.cols,record.final_tried);
            record.final_repaired=success;
            if(!success && intersections==IntersectionMode::final_and_channel) {
                Bits initial(N);
                for(int i=0;i<N;++i) initial[i]=llr[i]<0;
                int nr,nc;
                if(rectangle(initial,nr,nc,record.channel_tried)) {
                    out.swap(initial); success=true; record.channel_repaired=true;
                }
            }
            if(success && !valid(out)) throw std::logic_error("Residual after rectangle repair");
        }
        Bits info;info.reserve(K);
        for(int r=16;r<255;++r) for(int c=16;c<255;++c) info.push_back(out[r*256+c]);
        if(trace) *trace=record;
        if(full_word) *full_word=std::move(out);
        return {std::move(info),success,iteration};
    }
};
}

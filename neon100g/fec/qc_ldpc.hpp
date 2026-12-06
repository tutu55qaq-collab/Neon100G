#pragma once
#include "product.hpp"
#include <fstream>
#include <numeric>
#include <random>

namespace neon {
class QcBch {
    static constexpr int Z=256, C=256, R=29, D=C-R;
    struct Edge {int column,shift;};
    std::array<std::vector<Edge>,R> layers;
    Bch2 outer{10,0x409,false}; // shortened BCH(1023,1003), not an extra full-rate inner code
    int max_iterations;
    int gain_eighths;
    int posterior_cap;
    std::array<int,R> decode_rows;
    bool interleave_outer;
    int inner_position(int outer_position) const {
        return interleave_outer?(outer_position*257)%INNER_K:outer_position;
    }
    void make_graph() {
        std::mt19937 rng(0x4e514332);
        std::vector<uint8_t> used(R*R*Z);
        auto difference=[&](int a,int b,int x,int y)->uint8_t& {
            if(a>b) {std::swap(a,b);std::swap(x,y);}
            return used[(a*R+b)*Z+((y-x)&255)];
        };
        // A dual-diagonal parity partition makes systematic encoding causal.
        for(int r=0;r<R;++r) {
            layers[r].push_back({D+r,0});
            if(r+1<R) {layers[r+1].push_back({D+r,0});difference(r,r+1,0,0)=1;}
        }
        for(int col=0;col<D;++col) {
            int degree=col%5==0?5:3;
            std::array<int,R> order; std::iota(order.begin(),order.end(),0);
            for(int i=R-1;i>0;--i) std::swap(order[i],order[rng()%unsigned(i+1)]);
            std::stable_sort(order.begin(),order.end(),[&](int a,int b){return layers[a].size()<layers[b].size();});
            std::array<int,5> shifts{};
            for(int i=0;i<degree;++i) {
                int start=rng()%Z, s=-1;
                for(int off=0;off<Z;++off) {
                    int v=(start+off)&255; bool free=true;
                    for(int j=0;j<i;++j) if(difference(order[j],order[i],shifts[j],v)) free=false;
                    if(free) {s=v;break;}
                }
                if(s<0) throw std::logic_error("No lift avoiding a four-cycle");
                shifts[i]=s;
                for(int j=0;j<i;++j) difference(order[j],order[i],shifts[j],s)=1;
                layers[order[i]].push_back({col,s});
            }
        }
    }
    bool valid(const Bits& bits) const {
        for(const auto& row:layers)
            for(int z=0;z<Z;++z) {
                int s=0;
                for(auto e:row) s^=bits[e.column*Z+((z+e.shift)&255)];
                if(s) return false;
            }
        return true;
    }
public:
    static constexpr int N=C*Z, INNER_K=D*Z, OUTER_WORDS=(INNER_K+1022)/1023, K=INNER_K-20*OUTER_WORDS;
    explicit QcBch(int iterations=6,bool interleave=false,int gain=6,bool clip=false,int cap=15,
                   const std::vector<int>& receive_order={}):
        max_iterations(iterations),gain_eighths(gain),posterior_cap(clip?cap:0),interleave_outer(interleave) {
        if(gain<1 || gain>8) throw std::invalid_argument("QC normalization must be between 1/8 and 1");
        if(clip && cap!=15 && cap!=31) throw std::invalid_argument("Invalid posterior cap");
        std::iota(decode_rows.begin(),decode_rows.end(),0);
        if(!receive_order.empty()) {
            auto sorted=receive_order;
            std::sort(sorted.begin(),sorted.end());
            if(sorted.size()!=R || !std::equal(sorted.begin(),sorted.end(),decode_rows.begin()))
                throw std::invalid_argument("Invalid receive layer permutation");
            std::copy(receive_order.begin(),receive_order.end(),decode_rows.begin());
        }
        make_graph();
    }
    void save_graph(const char* path) const {
        std::ofstream file(path);
        file<<"# QC lift 256. Each row lists variable-column:cyclic-shift pairs.\n";
        for(const auto& row:layers) {
            for(auto e:row) file<<e.column<<':'<<e.shift<<' ';
            file<<'\n';
        }
    }
    Bits encode(const Bits& info) const {
        if(info.size()!=K) throw std::invalid_argument("QC information length");
        Bits bits(N); int pos=0;
        for(int off=0;off<INNER_K;off+=1023) {
            int len=std::min(1023,INNER_K-off);
            for(int j=20;j<len;++j) bits[off+j]=info[pos++];
            outer.encode(bits.data()+off,len);
            if(outer.syndrome(bits.data()+off,len)) throw std::logic_error("Outer encoder");
        }
        if(interleave_outer) {
            Bits ordered(bits.begin(),bits.begin()+INNER_K);
            for(int i=0;i<INNER_K;++i) bits[inner_position(i)]=ordered[i];
        }
        for(int r=0;r<R;++r)
            for(int z=0;z<Z;++z) {
                int s=0;
                for(auto e:layers[r]) if(e.column!=D+r) s^=bits[e.column*Z+((z+e.shift)&255)];
                bits[(D+r)*Z+z]=s;
            }
        if(!valid(bits)) throw std::logic_error("QC encoder/syndrome disagreement");
        return bits;
    }
    DecodeResult decode(const Soft& llr,Bits* before_outer=nullptr,bool early_stop=true,
                        int sixth_outer_check=0,uint8_t* stop_flags=nullptr) const {
        if(llr.size()!=N) throw std::invalid_argument("QC LLR length");
        if(stop_flags) *stop_flags=0;
        std::vector<int16_t> posterior(llr.begin(),llr.end());
        std::array<Soft,R> messages;
        for(int r=0;r<R;++r) messages[r].resize(layers[r].size()*Z);
        Bits hard(N);
        auto decide=[&](){for(int j=0;j<N;++j) hard[j]=posterior[j]<0;};
        decide();
        int iter=0;
        while(iter<max_iterations && (!early_stop || !valid(hard))) {
            for(int r:decode_rows) {
                const auto& row=layers[r];
                for(int z=0;z<Z;++z) {
                    int first=32767,second=32767,arg=-1,sign=0;
                    for(int j=0;j<int(row.size());++j) {
                        auto e=row[j];int v=e.column*Z+((z+e.shift)&255);
                        int q=posterior[v]-messages[r][j*Z+z];
                        sign^=(q<0);
                        int mag=std::abs(q);
                        if(mag<first) {second=first;first=mag;arg=j;}
                        else if(mag<second) second=mag;
                    }
                    for(int j=0;j<int(row.size());++j) {
                        auto e=row[j];int v=e.column*Z+((z+e.shift)&255);
                        int q=posterior[v]-messages[r][j*Z+z];
                        int mag=std::min(7,(gain_eighths*(j==arg?second:first)+4)/8);
                        int msg=(sign^(q<0))?-mag:mag;
                        messages[r][j*Z+z]=int8_t(msg);
                        int sum=q+msg;
                        posterior[v]=int16_t(posterior_cap?std::max(-posterior_cap,std::min(posterior_cap,sum)):sum);
                    }
                }
            }
            ++iter;decide();
            if(stop_flags && iter<=7 && valid(hard)) *stop_flags|=uint8_t(1u<<(iter-1));
            if(iter==6 && max_iterations==7 && early_stop && sixth_outer_check) {
                // A provisional verdict uses only received hard decisions.
                // Correct a private copy so a failed trial cannot influence
                // the seventh inner pass or its persistent extrinsics.
                Bits provisional(INNER_K);
                for(int i=0;i<INNER_K;++i) provisional[i]=hard[inner_position(i)];
                bool pass=true;
                for(int off=0;off<INNER_K && pass;off+=1023) {
                    const int len=std::min(1023,INNER_K-off);
                    pass=sixth_outer_check==1 ? !outer.syndrome(provisional.data()+off,len) :
                                                outer.correct(provisional.data()+off,len);
                }
                if(pass) {
                    if(stop_flags) *stop_flags|=0x80;
                    break;
                }
            }
        }
        // The outer decoder may recover a word whose inner syndrome still fails.
        // Re-encoding uniquely regenerates the inner parity after outer correction.
        bool ok=true;
        Bits info;info.reserve(K);
        if(interleave_outer) {
            Bits ordered(INNER_K);
            for(int i=0;i<INNER_K;++i) ordered[i]=hard[inner_position(i)];
            std::copy(ordered.begin(),ordered.end(),hard.begin());
        }
        if(before_outer) before_outer->assign(hard.begin(),hard.begin()+INNER_K);
        for(int off=0;off<INNER_K;off+=1023) {
            int len=std::min(1023,INNER_K-off);
            ok=outer.correct(hard.data()+off,len) && ok;
            info.insert(info.end(),hard.begin()+off+20,hard.begin()+off+len);
        }
        return {std::move(info),ok,iter};
    }
};
}

#pragma once
#include "product.hpp"
#include "syndrome_span.hpp"

namespace neon {
// Exact LRB magnitudes, two transmitted lookup bits for each non-LRB repair.
inline int top4_nonweak_weight(int magnitude) {
    constexpr int levels[4]={0,2,5,7};
    return levels[magnitude>>1];
}
struct SparseCandidate {
    int subset=0,root_count=0,a=-1,b=-1,cost=63;
    bool same(const SparseCandidate& other) const {
        return subset==other.subset && a==other.a && b==other.b;
    }
    bool flip(int pos,int weak_index) const {
        return (weak_index>=0 && ((subset>>weak_index)&1)) || pos==a || pos==b;
    }
};

class Top4Product : public Product256 {
    Bch2 lookup{8,0x11d,true};
    bool narrow_second;
public:
    int attempted=0,certified=0;
    explicit Top4Product(bool narrow):narrow_second(narrow) {}
    void component(const std::array<int,256>& in,std::array<uint8_t,256>& hard,
                   std::array<int8_t,256>& ext,int start,int iteration,int width) const {
        int syndrome=0;
        for(int i=0;i<256;++i) {
            hard[i]=in[i]<0;
            if(hard[i]) syndrome^=lookup.check_bit(i);
        }
        std::array<int,6> weak{},weight{};
        std::array<int8_t,256> weak_index; weak_index.fill(-1);
        int count=0;
        for(int m=0;m<=7 && count<width;++m)
            for(int j=0;j<256 && count<width;++j) {
                const int pos=(start+j)&255;
                if(std::abs(in[pos])==m) {weak[count]=pos;weight[count]=m;weak_index[pos]=count++;}
            }
        std::array<int,64> subsets{},weights{};
        for(int i=0;i<width;++i) for(int m=0;m<(1<<i);++m) {
            subsets[m+(1<<i)]=subsets[m]^lookup.check_bit(weak[i]);
            weights[m+(1<<i)]=weights[m]+weight[i];
        }
        SparseCandidate best[4]; int used=0;
        for(int mask=0;mask<(1<<width);++mask) {
            const int repair=lookup.locate(syndrome^subsets[mask]);
            if(repair<0) continue;
            SparseCandidate c;c.subset=mask;c.cost=weights[mask];
            const int roots[2]={(repair&2047)-1,(repair>>11)-1};
            for(int pos:roots) if(pos>=0) {
                const int j=weak_index[pos];
                if(j>=0) {
                    c.cost+=((c.subset>>j)&1)?-weight[j]:weight[j];
                    c.subset^=1<<j;
                } else {
                    c.cost+=top4_nonweak_weight(std::abs(in[pos]));
                    if(c.root_count++==0) c.a=pos; else c.b=pos;
                }
            }
            if(c.b>=0 && c.b<c.a) std::swap(c.a,c.b);
            if(used==4 && c.cost>=best[3].cost) continue;
            bool duplicate=false;
            for(int i=0;i<used;++i) duplicate|=c.same(best[i]);
            if(duplicate) continue;
            // Enumeration order is the stable tiebreaker for equal cost.
            int i=std::min(3,used);
            while(i && best[i-1].cost>c.cost) {best[i]=best[i-1];--i;}
            best[i]=c;used=std::min(4,used+1);
        }
        if(!used) {ext.fill(0);return;}
        for(int pos=0;pos<256;++pos) {
            const bool toggle=best[0].flip(pos,weak_index[pos]);
            hard[pos]^=toggle;
            const int sign=hard[pos]?-1:1;
            int vote=sign*(iteration+1);
            for(int k=1;k<used;++k) if(best[k].flip(pos,weak_index[pos])!=toggle) {
                vote=sign*(best[k].cost-best[0].cost)-in[pos];
                vote=(vote+(vote>0?1:-1))/2;break;
            }
            ext[pos]=int8_t(sat(vote));
        }
    }
    DecodeResult decode(const Soft& channel) {
        if(channel.size()!=N) throw std::invalid_argument("Pruned product word length");
        Bits word(N); Soft ext(N);
        for(int i=0;i<N;++i) word[i]=channel[i]<0;
        std::array<int,256> in;
        std::array<uint8_t,256> h;
        std::array<int8_t,256> feedback;
        bool ok=valid(word); int rounds=0;
        while(!ok && rounds<4) {
            const int width=rounds==0?6:rounds==1?(narrow_second?5:6):4;
            for(int dir=0;dir<2;++dir) for(int line=0;line<256;++line) {
                auto index=[=](int j){return dir?256*j+line:256*line+j;};
                if(rounds==3) {
                    for(int j=0;j<256;++j) h[j]=word[index(j)];
                    lookup.correct(h.data(),256);
                    for(int j=0;j<256;++j) word[index(j)]=h[j];
                } else {
                    for(int j=0;j<256;++j) in[j]=sat(channel[index(j)]+ext[index(j)]);
                    component(in,h,feedback,(53*line+17*rounds+dir*7)&255,rounds,width);
                    for(int j=0;j<256;++j) {ext[index(j)]=feedback[j];if(dir) word[index(j)]=h[j];}
                }
            }
            ++rounds;ok=valid(word);
        }
        if(!ok) {
            int nr,nc;bool tried;
            ok=rectangle(word,nr,nc,tried);
            if(!ok) {
                Bits initial(N);
                for(int i=0;i<N;++i) initial[i]=channel[i]<0;
                if(rectangle(initial,nr,nc,tried)) {word.swap(initial);ok=true;}
            }
            if(!ok) {
                ++attempted;
                Bits proposal;
                if(syndrome_span(word,lookup,false,proposal).valid) {word.swap(proposal);ok=true;++certified;}
            }
        }
        Bits info;info.reserve(K);
        for(int r=16;r<255;++r) for(int c=16;c<255;++c) info.push_back(word[256*r+c]);
        return {std::move(info),ok,rounds};
    }
};
}

#pragma once
#include "bch.hpp"
#include <array>

namespace neon {
// If a small set of columns spans all observed row syndromes, solve each row
// on those coordinates. Rank, support uniqueness and both product checks are required.
struct SpanTrial { int rank=0,coordinates=0; bool valid=false; };
inline SpanTrial syndrome_span(const Bits& word,const Bch2& bch,bool transpose,Bits& proposal) {
    constexpr int n=256,limit=8;
    if(word.size()!=n*n) throw std::invalid_argument("Product word length");
    std::array<int,n> checks{};
    std::array<int,17> basis{};
    SpanTrial result;
    auto reduce=[&](int value) {
        for(int bit=16;bit>=0;--bit) if((value>>bit)&1) value^=basis[bit];
        return value;
    };
    auto index=[=](int line,int pos){return transpose?pos*n+line:line*n+pos;};
    for(int line=0;line<n;++line) {
        int s=0;
        for(int pos=0;pos<n;++pos) if(word[index(line,pos)]) s^=bch.check_bit(pos);
        checks[line]=s;
        int remainder=reduce(s);
        if(remainder) {
            if(++result.rank>limit) return result;
            int pivot=16;while(!((remainder>>pivot)&1)) --pivot;
            basis[pivot]=remainder;
        }
    }
    if(!result.rank) return result;
    std::array<int,limit> positions{};
    for(int pos=0;pos<n;++pos) if(reduce(bch.check_bit(pos))==0) {
        if(++result.coordinates>limit) return result;
        positions[result.coordinates-1]=pos;
    }
    if(result.coordinates!=result.rank) return result;
    std::array<int,1<<limit> synd{};
    const int count=1<<result.rank;
    for(int j=0;j<result.rank;++j)
        for(int m=0;m<(1<<j);++m) synd[m+(1<<j)]=synd[m]^bch.check_bit(positions[j]);
    auto sorted=synd;
    std::sort(sorted.begin(),sorted.begin()+count);
    if(std::adjacent_find(sorted.begin(),sorted.begin()+count)!=sorted.begin()+count) return result;
    proposal=word;
    for(int line=0;line<n;++line) {
        int mask=0;while(mask<count && synd[mask]!=checks[line]) ++mask;
        if(mask==count) return result;
        for(int j=0;j<result.rank;++j) if((mask>>j)&1) proposal[index(line,positions[j])]^=1;
    }
    std::array<int,n> columns{};
    for(int r=0;r<n;++r) {
        if(bch.syndrome(proposal.data()+r*n,n)) return result;
        for(int c=0;c<n;++c) if(proposal[r*n+c]) columns[c]^=bch.check_bit(r);
    }
    result.valid=std::none_of(columns.begin(),columns.end(),[](int s){return s!=0;});
    return result;
}
}

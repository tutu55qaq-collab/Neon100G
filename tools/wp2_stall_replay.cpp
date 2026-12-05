// Diagnose a naturally rejected AWGN word. Only LLR and receiver decisions enter repair.
#include "../neon100g/fec/product.hpp"
#include "../neon100g/fec/syndrome_span.hpp"
#include <fstream>
#include <iostream>
#include <string>
using namespace neon;
constexpr int N=256;
template<class T> void read_vector(const std::string& path,T& v) {
    std::ifstream f(path,std::ios::binary);f.read(reinterpret_cast<char*>(v.data()),v.size());
    if(f.gcount()!=int(v.size()) || f.peek()!=std::char_traits<char>::eof()) throw std::runtime_error("Capture length");
}
void syndromes(const Bits& hard,const Bch2& bch,std::array<int,N>& rows,std::array<int,N>& cols) {
    rows.fill(0);cols.fill(0);
    for(int r=0;r<N;++r) for(int c=0;c<N;++c) if(hard[r*N+c]) {
        rows[r]^=bch.check_bit(c);cols[c]^=bch.check_bit(r);
    }
}
int distance(const Bits& a,const Bits& b) {
    int e=0;for(size_t j=0;j<a.size();++j) e+=a[j]!=b[j];return e;
}
// Solve over GF(2) on the disputed coordinates only. A unique solution is required.
// The decoder rejects inconsistent or rank-deficient systems with no read of the transmitted word.
bool erase_disagreements(const Product256& codec,const Bch2& bch,const Bits& base,const Bits& other,
                         Bits& candidate,int& unknowns,int& rank) {
    std::vector<int> pos;for(int i=0;i<N*N;++i) if(base[i]!=other[i]) pos.push_back(i);
    unknowns=pos.size();rank=0;
    if(!unknowns || unknowns>128) return false;
    // Each row contains up to 128 erased coefficients plus the right-hand side.
    using Row=std::array<uint64_t,3>;
    std::vector<Row> matrix(2*N*17);
    std::array<int,N> rs,cs;syndromes(base,bch,rs,cs);
    for(int r=0;r<N;++r) for(int k=0;k<17;++k) {
        matrix[r*17+k][2]=(rs[r]>>k)&1;matrix[(N+r)*17+k][2]=(cs[r]>>k)&1;
    }
    for(int j=0;j<unknowns;++j) {
        int r=pos[j]/N,c=pos[j]%N;uint64_t bit=uint64_t(1)<<(j%64);
        for(int k=0;k<17;++k) {
            if((bch.check_bit(c)>>k)&1) matrix[r*17+k][j/64]|=bit;
            if((bch.check_bit(r)>>k)&1) matrix[(N+c)*17+k][j/64]|=bit;
        }
    }
    for(int j=0;j<unknowns;++j) {
        uint64_t bit=uint64_t(1)<<(j%64);int pick=rank;
        while(pick<int(matrix.size()) && !(matrix[pick][j/64]&bit)) ++pick;
        if(pick==int(matrix.size())) return false;
        std::swap(matrix[rank],matrix[pick]);
        for(int r=0;r<int(matrix.size());++r) if(r!=rank && (matrix[r][j/64]&bit))
            for(int k=0;k<3;++k) matrix[r][k]^=matrix[rank][k];
        ++rank;
    }
    for(int j=rank;j<int(matrix.size());++j) if(matrix[j][2]) return false;
    candidate=base;
    for(int j=0;j<unknowns;++j) if(matrix[j][2]) candidate[pos[j]]^=1;
    if(!codec.valid(candidate)) throw std::logic_error("Invalid erasure solution");
    return true;
}
int main(int argc,char** argv) {
    if(argc!=2) return 2;
    std::string stem=argv[1];
    Soft channel(N*N),extrinsic(N*N);Bits tx(N*N),hard(N*N),previous(N*N),alternative,reference;
    read_vector(stem+".llr",channel);read_vector(stem+".tx",tx);
    Product256 codec(6,4,true,false,IntersectionMode::final_and_channel);
    Bch2 bch(8,0x11d,true);
    for(int i=0;i<N*N;++i) hard[i]=channel[i]<0;
    std::array<int,N> in,rs,cs;std::array<int8_t,N> out_ext;std::array<uint8_t,N> out_hard;
    std::cout<<"half,failed_rows,failed_cols,terminal_bit_errors,disagreements,rank,unique_valid,repaired_terminal_errors,"
                "span_rows_rank,span_rows_support,span_rows_valid,span_rows_errors,"
                "span_cols_rank,span_cols_support,span_cols_valid,span_cols_errors\n";
    for(int half=0;half<8;++half) {
        previous=hard;int direction=half%2;
        for(int line=0;line<N;++line) {
            for(int j=0;j<N;++j) {
                int p=direction?j*N+line:line*N+j;
                in[j]=sat(int(channel[p])+extrinsic[p]);
            }
            codec.decode_component(in,out_hard,out_ext,(53*line+17*(half/2)+direction*7)&255,half/2);
            for(int j=0;j<N;++j) {
                int p=direction?j*N+line:line*N+j;hard[p]=out_hard[j];extrinsic[p]=out_ext[j];
            }
        }
        syndromes(hard,bch,rs,cs);
        int count,rank;
        bool repaired=erase_disagreements(codec,bch,hard,previous,alternative,count,rank);
        std::cout<<half+1<<','<<std::count_if(rs.begin(),rs.end(),[](int x){return x!=0;})<<','
                 <<std::count_if(cs.begin(),cs.end(),[](int x){return x!=0;})<<','<<distance(hard,tx)<<','
                 <<count<<','<<rank<<','<<repaired<<','<<(repaired?distance(alternative,tx):-1);
        for(bool transposed:{false,true}) {
            auto span=syndrome_span(hard,bch,transposed,alternative);
            std::cout<<','<<span.rank<<','<<span.coordinates<<','<<span.valid<<','<<(span.valid?distance(alternative,tx):-1);
            if(half==7 && span.valid) {
                std::ofstream repaired(stem+(transposed?".col":".row"),std::ios::binary);
                repaired.write(reinterpret_cast<const char*>(alternative.data()),alternative.size());
            }
        }
        std::cout<<'\n';
    }
    auto released=codec.decode(channel,nullptr,&reference);
    if(released.valid || reference!=hard) throw std::logic_error("Capture differs from the released decoder");
    std::ofstream captured(stem+".hard",std::ios::binary);
    captured.write(reinterpret_cast<const char*>(hard.data()),hard.size());
}

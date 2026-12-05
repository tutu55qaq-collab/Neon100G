// Generate terminal hard/extrinsic expectations from the measured damped software implementation.
#include "../neon100g/fec/product.hpp"
#include <cmath>
#include <fstream>
#include <random>
#include <string>
using namespace neon;
constexpr char digit[]="0123456789abcdef";
template<class T> void nibbles(std::ostream& f,const T& a) {
    for(int j=255;j>=0;--j) f<<digit[(a[j]+16)&15];
}
template<class T> void bits(std::ostream& f,const T& a) {
    for(int j=252;j>=0;j-=4) f<<digit[a[j]|a[j+1]<<1|a[j+2]<<2|a[j+3]<<3];
}
int main(int argc,char** argv) {
    Product256 flat(6,4,true,false,IntersectionMode::final_and_channel),
               taper(6,4,true,true,IntersectionMode::final_and_channel);
    const bool use_taper=argc==2 && std::string(argv[1])=="taper";
    if(argc>2 || (argc==2 && !use_taper && std::string(argv[1])!="flat")) return 2;
    std::mt19937 g(0xabe323);
    std::ofstream components("soft-components.txt"),words("soft-words.txt");
    std::ofstream frames("reference-frames.bin",std::ios::binary);
    std::mt19937 payload(0x2d75);
    for(int n=0;n<384;++n) {
        std::array<int,256> q; std::array<uint8_t,256> hard; std::array<int8_t,256> ext;
        int start=(n==0?255:g()%256), iter=n%4;
        for(auto& v:q) v=n<32 ? (n%3==0?0:n%3==1?7:-7) : int(g()%15)-7;
        if(n>=32 && n<192) for(auto& v:q) v=g()%24==0?-(1+int(g()%7)):int(g()%8);
        (n&4?taper:flat).decode_component(q,hard,ext,start,iter);
        components<<start<<' '<<iter<<' '<<bool(n&4)<<' '; nibbles(components,q);
        components<<' ';bits(components,hard);components<<' ';nibbles(components,ext);components<<'\n';
    }
    for(int which=0;which<5;++which) {
        Bits info(Product256::K); for(auto& v:info) v=g()&1;
        for(int frame=0;frame<2;++frame) {
            constexpr int length=8+3524+4;
            Bits record(length);
            uint64_t seq=0x100000000ULL+2*which+frame;
            for(int b=0;b<8;++b) record[b]=uint8_t(seq>>(56-8*b));
            for(int b=8;b<length-4;++b) record[b]=uint8_t(payload());
            uint32_t crc=~uint32_t(0);
            for(int b=0;b<length-4;++b) {
                crc^=record[b];
                for(int k=0;k<8;++k) crc=(crc>>1)^(0xedb88320u&uint32_t(-int(crc&1)));
            }
            crc=~crc;
            for(int b=0;b<4;++b) record[length-4+b]=uint8_t(crc>>(24-8*b));
            for(int b=0;b<length*8;++b) info[frame*length*8+b]=(record[b/8]>>(7-b%8))&1;
            frames.write(reinterpret_cast<const char*>(record.data()),length);
        }
        Bits transmitted=taper.encode(info),out;
        Soft llr(Product256::N);
        std::normal_distribution<double> noise(0,1);
        for(int j=0;j<Product256::N;++j) {
            double y=1+.47*noise(g);
            llr[j]=which==4?sat(int(std::nearbyint((transmitted[j]?-y:y)/(.47*.47)))):(transmitted[j]?-7:7);
        }
        if(which>=1 && which<=3)
            for(int i=0;i<(which==2?4:3);++i) for(int j=0;j<(which==3?5:which==2?4:3);++j)
                llr[(33+i*11)*256+42+j*13]*=-1;
        IntersectionTrace trace;
        auto d=(use_taper?taper:flat).decode(llr,&trace,&out);
        int errors=0;for(int k=0;k<Product256::N;++k) errors+=out[k]!=transmitted[k];
        words<<which<<' '<<d.valid<<' '<<d.iterations<<' '<<trace.channel_repaired<<' '<<errors<<'\n';
        for(int r=0;r<256;++r) {
            nibbles(words,llr.data()+256*r);words<<' ';bits(words,out.data()+256*r);words<<'\n';
        }
    }
}

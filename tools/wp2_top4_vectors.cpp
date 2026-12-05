#include "../neon100g/fec/top4.hpp"
#include <fstream>
#include <random>
#include <string>
using namespace neon;
template<class Line> static std::string nibbles(const Line& line) {
    const char digits[]="0123456789abcdef";std::string s;
    for(int i=255;i>=0;--i) s+=digits[int(line[i])&15];
    return s;
}
static std::string hexword(const std::array<uint8_t,256>& bits) {
    const char digits[]="0123456789abcdef";std::string s;
    for(int i=252;i>=0;i-=4) s+=digits[bits[i]+2*bits[i+1]+4*bits[i+2]+8*bits[i+3]];
    return s;
}
int main(int argc,char** argv) {
    if(argc!=2) return 2;
    const int width=std::stoi(argv[1]);
    Bch2 bch(8,0x11d,true);Top4Product code(false);std::mt19937 rng(0xcd14001);
    std::ofstream out("components.txt");
    for(int n=0;n<768;++n) {
        std::array<int,256> input{};std::array<int8_t,256> ext{};
        std::array<uint8_t,256> h{},data{},signs{};
        for(int j=16;j<255;++j) data[j]=rng()&1;
        bch.encode(data.data(),256);
        for(int j=0;j<256;++j) {
            const int m=n<256?(n%7+1):int(rng()&7);
            input[j]=data[j]?-m:m;
        }
        for(int j=0;j<n%19;++j) {int p=rng()&255;input[p]=-input[p];}
        if(n>=640) for(int j=0;j<256;++j) input[j]=int(rng()%15)-7;
        const int start=n&255,iter=(n>>3)%3;
        for(int j=0;j<256;++j) signs[j]=input[j]<0;
        bool ok=true;
        if(width) code.component(input,h,ext,start,iter,width);
        else {h=signs;ok=bch.correct(h.data(),256);}
        out<<start<<' '<<iter<<' '<<nibbles(input)<<' '<<hexword(signs)<<' '<<hexword(h)<<' '<<nibbles(ext)<<' '<<ok<<'\n';
    }
    return out?0:1;
}

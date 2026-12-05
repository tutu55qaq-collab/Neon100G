// Construct inner-valid words with outer faults. The terminal reference remains
// the original independent application traffic. No transmitted bit enters the RTL.
#include "../neon100g/fec/qc_ldpc.hpp"
#include <sstream>
#include <string>
using namespace neon;

int main() {
    QcBch code(6,true);
    Bch2 outer(10,0x409,false);
    std::array<std::vector<std::pair<int,int>>,29> layers;
    std::ifstream graph("qc-base.txt");
    std::string line;
    std::getline(graph,line);
    for(auto& layer:layers) {
        if(!std::getline(graph,line)) return 2;
        std::istringstream entries(line);
        int column,shift;char colon;
        while(entries>>column>>colon>>shift) layer.emplace_back(column,shift);
    }
    for(int w=0;w<3;++w) {
        std::string source="window-"+std::to_string(w);
        Bits info(QcBch::K);
        if(!std::ifstream(source+".info",std::ios::binary).read((char*)info.data(),info.size())) return 3;
        if(w==2) info[4096]^=1; // Valid FEC word, wrong payload covered by the independent CRC.
        auto bits=code.encode(info);
        auto flip=[&](int group,int pos){bits[((group*1023+pos)*257)%QcBch::INNER_K]^=1;};
        if(w==0) {
            flip(0,20);flip(0,1022);flip(3,40);flip(56,0);flip(56,823);
        } else if(w==1) {
            int j=22;
            while(j<1023 && outer.locate(outer.check_bit(20)^outer.check_bit(21)^outer.check_bit(j))>=0) ++j;
            if(j==1023) return 4;
            flip(36,20);flip(36,21);flip(36,j);
        }
        for(int r=0;r<29;++r) for(int z=0;z<256;++z) {
            uint8_t parity=0;
            for(auto e:layers[r]) if(e.first!=227+r) parity^=bits[e.first*256+((z+e.second)&255)];
            bits[(227+r)*256+z]=parity;
        }
        Soft llr(bits.size());
        for(size_t i=0;i<bits.size();++i) llr[i]=bits[i]?-7:7;
        auto decoded=code.decode(llr);
        if(decoded.iterations!=0 || decoded.valid!=(w!=1)) return 5;
        std::string dest="control-"+std::to_string(w);
        std::ofstream(dest+".llr",std::ios::binary).write((char*)llr.data(),llr.size());
        std::ofstream(dest+".info",std::ios::binary).write((char*)decoded.info.data(),decoded.info.size());
        std::ofstream(dest+".status")<<int(decoded.valid)<<' '<<decoded.iterations<<'\n';
    }
}

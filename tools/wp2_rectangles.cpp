// Check every recovered bit, including both dimensions' parity and extension coordinates.
#include "../neon100g/fec/product.hpp"
#include <iostream>
#include <random>
#include <string>
using namespace neon;

int main() {
    Product256 baseline(6,4,true), final(6,4,true,false,IntersectionMode::final_only),
               replay(6,4,true,false,IntersectionMode::final_and_channel);
    std::mt19937 rng(0x1703);
    Bits message(Product256::K);
    for(auto& v:message) v=rng()&1;
    const Bits tx=baseline.encode(message);
    std::cout<<"shape,origin,decoder,flips,final_rows,final_cols,final_tried,final_fixed,"
                "channel_tried,channel_fixed,valid,word_errors,info_errors\n";
    for(const std::string shape:{"3x3","4x4","4x4-minus-diagonal","3x5","5x5","6x6"}) {
        int rows=shape[0]-'0',cols=shape[2]-'0';
        for(int origin=0;origin<3;++origin) {
            const Bits& ref=origin==0?Bits(Product256::N):tx;
            Soft channel(ref.size());
            for(size_t i=0;i<ref.size();++i) channel[i]=ref[i]?-7:7;
            int flips=0;
            for(int i=0;i<rows;++i) for(int j=0;j<cols;++j) {
                if(shape=="4x4-minus-diagonal" && i==j) continue;
                int r=origin==2?(255+11*i)&255:33+11*i;
                int c=origin==2?(255+13*j)&255:42+13*j;
                channel[r*256+c]*=-1;++flips;
            }
            for(int mode=0;mode<3;++mode) {
                Bits out; IntersectionTrace t;
                auto result=(mode==0?baseline:mode==1?final:replay).decode(channel,&t,&out);
                int word=0,info=0;
                for(size_t i=0;i<ref.size();++i) word+=out[i]!=ref[i];
                for(size_t i=0;i<message.size();++i) info+=result.info[i]!=(origin?message[i]:0);
                if(result.valid!=baseline.valid(out)) throw std::logic_error("decoder valid mismatch");
                if(mode==2 && (shape=="3x3" || shape=="4x4") && (word || !result.valid))
                    throw std::logic_error("isolated rectangle regression");
                std::cout<<shape<<','<<origin<<','<<mode<<','<<flips<<','<<t.rows<<','<<t.cols<<','
                    <<t.final_tried<<','<<t.final_repaired<<','<<t.channel_tried<<','<<t.channel_repaired
                    <<','<<result.valid<<','<<word<<','<<info<<'\n';
            }
        }
    }
}

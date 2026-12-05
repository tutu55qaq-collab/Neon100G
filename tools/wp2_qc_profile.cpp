// Observe final inner decisions and ordered pass counts outside the decoder.
#define main neon_comparison_entry
#include "wp2_fec.cpp"
#undef main

struct ProfileQc : QcBch {
    Bits received;
    bool early;
    int sixth_check;
    ProfileQc(int passes,int clip,bool stop,int check):QcBch(passes,true,6,clip!=0,clip==2?31:15),early(stop),sixth_check(check) {}
    DecodeResult decode(const Soft& channel) { return QcBch::decode(channel,&received,early,sixth_check); }
};

int main(int argc,char** argv) {
    if(argc<7 || argc>9) return 2;
    ProfileQc codec(std::stoi(argv[3]),std::stoi(argv[4]),std::stoi(argv[5])!=0,argc>=8?std::stoi(argv[7]):0);
    const auto payload=argc==9?make_records(unsigned(std::stoul(argv[8]))):make_records();
    std::ofstream passes("ordered.bin",std::ios::binary);
    std::map<int,int> weights;
    const bool capture=std::stoi(argv[6])!=0;
    std::ofstream soft,outer,tx;
    if(capture) {
        soft.open("channel.bin",std::ios::binary); outer.open("outer.bin",std::ios::binary);
        tx.open("terminal.bin",std::ios::binary);
        tx.write(reinterpret_cast<const char*>(payload.data()),payload.size());
    }
    measure_observed(codec,payload,std::stod(argv[1]),"qc_bch",unsigned(std::stoul(argv[2])),
        [&](int,const Bits& word,const Soft& llr,const DecodeResult& d) {
            passes.put(char(d.iterations));
            for(int off=0;off<QcBch::INNER_K;off+=1023) {
                int wrong=0;
                for(int i=off;i<std::min(off+1023,int(QcBch::INNER_K));++i)
                    wrong+=codec.received[i]!=word[(257*i)%QcBch::INNER_K];
                ++weights[wrong];
            }
            if(capture) {
                soft.write(reinterpret_cast<const char*>(llr.data()),llr.size());
                outer.write(reinterpret_cast<const char*>(codec.received.data()),codec.received.size());
            }
        });
    std::ofstream out("weights.txt");
    for(auto item:weights) out<<item.first<<' '<<item.second<<'\n';
    return (!out || !passes || (capture && (!soft || !outer || !tx)))?1:0;
}

// The order is read by the receiver. QcBch::encode retains the natural
// dual-diagonal construction for every run, including the baseline replay.
#define main neon_comparison_entry
#include "wp2_fec.cpp"
#undef main

struct RowReceiver:QcBch {
    bool forced,capture;
    uint8_t stop_flags=0;
    Bits outer_bits;
    RowReceiver(const std::vector<int>& rows,bool six,bool keep,int cap):QcBch(six?6:7,true,6,true,cap,rows),forced(six),capture(keep) {}
    DecodeResult decode(const Soft& samples) {return QcBch::decode(samples,capture?&outer_bits:nullptr,!forced,1,&stop_flags);}
};

int main(int argc,char** argv) {
    if(argc!=4 && argc!=5) return 2;
    std::ifstream f("rows.txt");std::vector<int> rows;int row;
    while(f>>row) rows.push_back(row);
    if(rows.size()!=29) return 2;
    bool capture=argc==5 && std::string(argv[4])=="capture";
    bool clip15=argc==5 && std::string(argv[4])=="clip15";
    if(argc==5 && !capture && !clip15) return 2;
    RowReceiver receiver(rows,std::stoi(argv[3])!=0,capture,clip15?15:31);
    std::ofstream passes("passes.bin",std::ios::binary);
    std::ofstream flags("stop-flags.bin",std::ios::binary);
    std::ofstream channel,outer,terminal;
    auto records=make_records();
    if(capture) {
        channel.open("channel.bin",std::ios::binary);outer.open("outer.bin",std::ios::binary);terminal.open("terminal.bin",std::ios::binary);
        terminal.write(reinterpret_cast<const char*>(records.data()),records.size());
    }
    measure_observed(receiver,records,std::stod(argv[1]),"qc_bch",unsigned(std::stoul(argv[2])),
        [&](int,const Bits&,const Soft& llr,const DecodeResult& d) {
            passes.put(char(d.iterations));
            flags.put(char(receiver.stop_flags));
            if(capture) {
                channel.write(reinterpret_cast<const char*>(llr.data()),llr.size());
                outer.write(reinterpret_cast<const char*>(receiver.outer_bits.data()),receiver.outer_bits.size());
            }
        });
    return !passes || !flags || (capture && (!channel || !outer || !terminal));
}

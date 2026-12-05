// Reuse the original transmitter, AWGN stream and record accounting byte-for-byte.
#define main neon_original_comparison_driver
#include "wp2_fec.cpp"
#undef main
#include "../neon100g/fec/top4.hpp"
int main(int argc,char** argv) {
    if(argc!=5 || std::string(argv[2])!="top4") return 2;
    const std::string schedule=argv[4];
    if(schedule!="64-64-16-1" && schedule!="64-32-16-1") return 2;
    Top4Product slim(schedule=="64-32-16-1");
    measure(slim,make_records(),std::stod(argv[1]),"product",unsigned(std::stoul(argv[3])));
    return 0;
}

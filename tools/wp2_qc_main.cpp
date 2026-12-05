// Run the existing interleaved outer BCH and six-iteration optical QC reference
// without also executing the discontinued Chase comparison.
#define main neon_original_comparison_driver
#include "wp2_fec.cpp"
#undef main
int main(int argc,char** argv) {
    int passes=6,gain=6;
    if(argc>=5 && std::string(argv[argc-2])=="--gain-eighths") {
        gain=std::stoi(argv[argc-1]);
        argc-=2;
    }
    if(argc>=5 && std::string(argv[argc-2])=="--passes") {
        passes=std::stoi(argv[argc-1]);
        if(passes<1 || passes>12) return 2;
        argc-=2;
    }
    if(argc!=3 && argc!=4) return 2;
    QcBch codec(passes,true,gain);
    codec.save_graph("qc-base.txt");
    const auto payload=argc==4?make_records(unsigned(std::stoul(argv[3]))):make_records();
    measure(codec,payload,std::stod(argv[1]),"qc_bch",unsigned(std::stoul(argv[2])));
    return 0;
}

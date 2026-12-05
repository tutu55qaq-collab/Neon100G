// Run the existing interleaved outer BCH and six-iteration optical QC reference
// without also executing the discontinued Chase comparison.
#define main neon_original_comparison_driver
#include "wp2_fec.cpp"
#undef main
int main(int argc,char** argv) {
    if(argc!=3 && argc!=4) return 2;
    QcBch codec(6,true);
    codec.save_graph("qc-base.txt");
    const auto payload=argc==4?make_records(unsigned(std::stoul(argv[3]))):make_records();
    measure(codec,payload,std::stod(argv[1]),"qc_bch",unsigned(std::stoul(argv[2])));
    return 0;
}

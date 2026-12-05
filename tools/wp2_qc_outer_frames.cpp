// Convert independently encoded QC frames to received, deinterleaved outer
// constituents. Exercise the bounded outer decoder and the actual CRC separately.
#define main original_qc_comparison_main
#include "wp2_fec.cpp"
#undef main
int main() {
    QcBch codec(6,true);
    Bch2 outer(10,0x409,false);
    auto tx=make_records();
    std::ofstream("parallel-reference.bin",std::ios::binary).write((char*)tx.data(),tx.size());
    for(int scenario=0;scenario<2;++scenario) {
        std::string prefix="parallel-"+std::to_string(scenario);
        std::ofstream constituents(prefix+"-input.bin",std::ios::binary),verdicts(prefix+"-words.bin",std::ios::binary);
        Bits received(tx.size());
        std::mt19937 fill(0x60652);
        for(int w=0;w<WORDS;++w) {
            Bits info(QcBch::K);
            for(int j=0;j<QcBch::K;++j) {
                int bit=w*QcBch::K+j;
                info[j]=bit<8*int(tx.size())?((tx[bit/8]>>(7-bit%8))&1):(fill()&1);
            }
            auto codeword=codec.encode(info);
            int cursor=w*QcBch::K;
            uint8_t word_ok=1;
            for(int group=0;group<57;++group) {
                int length=group==56?824:1023;
                Bits x(1023);
                for(int j=0;j<length;++j) x[j]=codeword[((group*1023+j)*257)%QcBch::INNER_K];
                if(scenario && w==7 && group==36) {
                    int j=22;
                    while(outer.locate(outer.check_bit(20)^outer.check_bit(21)^outer.check_bit(j))>=0) ++j;
                    x[20]^=1;x[21]^=1;x[j]^=1;
                } else if(scenario && w==190 && group==8) {
                    x[99]^=1;outer.encode(x.data(),length);
                } else {
                    int p=(w*11+group*31)%length;
                    x[p]^=1;
                    if((group+w)%2) x[(p+length-1)%length]^=1;
                }
                uint8_t bytes[128]={};
                for(int j=0;j<1023;++j) {
                    int b=j<length?x[j]:(j&1); // ignored shortened high positions
                    bytes[j/8]|=b<<(j%8);
                }
                constituents.write((char*)bytes,128);
                word_ok&=outer.correct(x.data(),length);
                for(int j=20;j<length;++j,++cursor)
                    if(cursor<8*int(received.size())) received[cursor/8]|=x[j]<<(7-cursor%8);
            }
            if(cursor!=(w+1)*QcBch::K) return 2;
            verdicts.write((char*)&word_ok,1);
        }
        std::ofstream(prefix+"-records.bin",std::ios::binary).write((char*)received.data(),received.size());
        if(!scenario && received!=tx) return 3;
    }
}

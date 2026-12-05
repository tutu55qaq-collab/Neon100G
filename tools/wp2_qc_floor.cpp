// Directed controls for the residual distribution and CRC assumptions.
#define main neon_old_comparison
#include "wp2_fec.cpp"
#undef main

int main() {
    QcBch qc(7,true); Bch2 bch(10,0x409,false);
    auto reference=make_records();
    auto different=reference;
    const uint8_t difference[]={0x41,0x06,0x71,0xdb,0x01};
    for(int i=0;i<5;++i) different[24+i]^=difference[i];
    if(crc32(reference.data(),APP+8)!=crc32(different.data(),APP+8)) return 1;
    Bits in(QcBch::K),alternate(QcBch::K);
    for(int i=0;i<QcBch::K;++i) {
        in[i]=(reference[i/8]>>(7-i%8))&1;
        alternate[i]=(different[i/8]>>(7-i%8))&1;
    }
    auto word=qc.encode(alternate),original=qc.encode(in);
    Soft received(QcBch::N);
    for(int i=0;i<QcBch::N;++i) received[i]=word[i]?-7:7;
    auto d=qc.decode(received);
    int wrong=0,distance=0;
    for(int i=0;i<QcBch::K;++i) wrong+=d.info[i]!=in[i];
    for(int i=0;i<QcBch::N;++i) distance+=word[i]!=original[i];
    if(!d.valid || d.info!=alternate || wrong!=15) return 2;
    Bits outer(QcBch::INNER_K);
    for(int i=0;i<QcBch::INNER_K;++i) outer[i]=word[(257*i)%QcBch::INNER_K];
    auto scattered=outer,cluster=outer;
    for(int p=0;p<QcBch::INNER_K;p+=1023) {
        int n=std::min(1023,int(QcBch::INNER_K)-p);
        scattered[p]^=1;scattered[p+n-1]^=1;
        if(!bch.correct(scattered.data()+p,n)) return 3;
    }
    if(scattered!=outer) return 4;
    cluster[0]^=1;cluster[1]^=1;cluster[2]^=1;
    bool reported=bch.correct(cluster.data(),1023);
    if(cluster==outer) return 5;
    std::cout<<"{\"scattered_corrected\":114,\"cluster_weight\":3,\"cluster_corrected_to_transmitted\":false,"
             <<"\"cluster_reported_valid\":"<<(reported?"true":"false")
             <<",\"qc_alternate_coded_distance\":"<<distance<<",\"delivered_alternate_payload_bit_errors\":"<<wrong
             <<",\"alternate_word_fec_valid\":true,\"equal_crc32\":"<<crc32(reference.data(),APP+8)<<"}\n";
}

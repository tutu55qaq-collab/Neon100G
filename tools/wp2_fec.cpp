// Complete 512-frame superframe: 255 words of 65,536 coded bits, 4,080 coded bytes/frame.
#include "../neon100g/fec/qc_ldpc.hpp"
#include "../neon100g/fec/syndrome_span.hpp"
#include <cmath>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
#include <string>

using namespace neon;
constexpr int FRAMES=512, WORDS=255, APP=3524, RECORD=APP+12;
static uint32_t crc32(const uint8_t* data,int length) {
    uint32_t crc=~uint32_t(0);
    for(int i=0;i<length;++i) {
        crc^=data[i];
        for(int j=0;j<8;++j) crc=(crc>>1)^(0xedb88320u&uint32_t(-int(crc&1)));
    }
    return ~crc;
}
static int pop8(unsigned x) {
    int n=0;
    for(;x;x&=x-1) ++n;
    return n;
}
static Bits make_records(unsigned payload_seed=0x71000321) {
    std::mt19937 rng(payload_seed); Bits bytes(FRAMES*RECORD);
    for(int i=0;i<FRAMES;++i) {
        uint8_t* f=bytes.data()+i*RECORD;
        uint64_t seq=0x100000000ULL+i;
        for(int j=0;j<8;++j) f[j]=uint8_t(seq>>(8*(7-j)));
        for(int j=8;j<8+APP;++j) f[j]=uint8_t(rng());
        uint32_t crc=crc32(f,8+APP);
        for(int j=0;j<4;++j) f[8+APP+j]=uint8_t(crc>>(24-8*j));
    }
    return bytes;
}
template<class Codec,class Observer>
static void measure_observed(Codec& codec,const Bits& bytes,double sigma,const std::string& label,unsigned noise_seed,Observer observe) {
    const int total_info=WORDS*Codec::K, frame_bits=bytes.size()*8;
    if(total_info<frame_bits || WORDS*Codec::N!=FRAMES*4080*8) throw std::logic_error("Frame budget");
    std::mt19937 fill(0x60652), rng(noise_seed);
    std::normal_distribution<double> normal(0.,1.);
    Bits recovered(bytes.size()),valid(WORDS);
    long long pre=0,post=0,zeros=0,info_errors=0,false_valid=0;
    std::map<int,int> histogram;
    const char* window_setting=std::getenv("NEON_CAPTURE_WORD_CENTER");
    const int center=window_setting?std::stoi(window_setting):-2;
    for(int w=0;w<WORDS;++w) {
        Bits msg(Codec::K);
        for(int j=0;j<Codec::K;++j) {
            int b=w*Codec::K+j;
            msg[j]=(b<frame_bits)?((bytes[b/8]>>(7-b%8))&1):(fill()&1);
        }
        auto word=codec.encode(msg);
        Soft llr(Codec::N);
        for(int j=0;j<Codec::N;++j) {
            // The same noise in the transmitted-symbol coordinate system for both codes.
            double signed_distance=1+sigma*normal(rng);
            double y=word[j]?-signed_distance:signed_distance;
            llr[j]=int8_t(sat(int(std::nearbyint(y/(sigma*sigma)))));
            pre+=signed_distance<0;post+=(llr[j]<0)!=bool(word[j]);zeros+=llr[j]==0;
        }
        auto d=codec.decode(llr);
        observe(w,word,llr,d);
        if(int(d.info.size())!=Codec::K) throw std::logic_error("Information length");
        if(window_setting && std::abs(w-center)<=1) {
            const std::string stem="window-"+std::to_string(w);
            std::ofstream soft(stem+".llr",std::ios::binary),info(stem+".info",std::ios::binary),flags(stem+".status");
            soft.write(reinterpret_cast<const char*>(llr.data()),llr.size());
            info.write(reinterpret_cast<const char*>(d.info.data()),d.info.size());
            flags<<int(d.valid)<<' '<<d.iterations<<'\n';
            if(!soft || !info || !flags) throw std::runtime_error("Cannot capture consecutive received words");
        }
        int delta=0;
        for(int j=0;j<Codec::K;++j) {
            int b=w*Codec::K+j;
            delta+=d.info[j]!=msg[j];
            if(b<frame_bits) recovered[b/8]|=uint8_t(d.info[j]<<(7-b%8));
        }
        valid[w]=d.valid; info_errors+=delta; false_valid+=d.valid && delta!=0;
        if((!d.valid || delta) && std::getenv("NEON_CAPTURE_FAILED_WORDS")) {
            const std::string stem=label+"-w"+std::to_string(w);
            std::ofstream soft_file(stem+".llr",std::ios::binary),reference_file(stem+".tx",std::ios::binary);
            soft_file.write(reinterpret_cast<const char*>(llr.data()),llr.size());
            reference_file.write(reinterpret_cast<const char*>(word.data()),word.size());
            if(!soft_file || !reference_file) throw std::runtime_error("Failed word capture");
        }
        ++histogram[d.iterations];
        if((w+1)%64==0) std::cerr<<label<<" words "<<w+1<<"/"<<WORDS<<std::endl;
    }
    int accepted=0,crc_fail=0,seq_fail=0,app_errors=0,delivered_errors=0;
    int corrupt_frames=0,crc_misses=0,missed_bits=0,code_rejects=0,delivered_corrupt=0;
    Bits frame_valid(FRAMES);
    for(int i=0;i<FRAMES;++i) {
        const uint8_t* out=recovered.data()+i*RECORD;
        const uint8_t* ref=bytes.data()+i*RECORD;
        bool seq_ok=std::equal(out,out+8,ref);
        uint32_t crc=crc32(out,APP+8),saved=0;
        for(int j=0;j<4;++j) saved=(saved<<8)|out[APP+8+j];
        bool crc_ok=crc==saved;
        int first=i*RECORD*8/Codec::K,last=((i+1)*RECORD*8-1)/Codec::K;
        bool code_ok=std::all_of(valid.begin()+first,valid.begin()+last+1,[](int x){return x!=0;});
        frame_valid[i]=code_ok;
        int errors=0;
        for(int j=0;j<APP;++j) errors+=pop8(ref[j+8]^out[j+8]);
        app_errors+=errors;crc_fail+=!crc_ok;seq_fail+=!seq_ok;
        corrupt_frames+=errors!=0; code_rejects+=!code_ok;
        if(errors && crc_ok) {++crc_misses; missed_bits+=errors;}
        if(seq_ok && crc_ok && code_ok) {++accepted;delivered_errors+=errors;delivered_corrupt+=errors!=0;}
    }
    if(std::getenv("NEON_CAPTURE_RECEIVED_RECORDS")) {
        for(const auto& item : {std::make_pair("rx-records.bin",&recovered),
                                std::make_pair("frame-fec.bin",&frame_valid)}) {
            std::ofstream file(item.first,std::ios::binary);
            file.write(reinterpret_cast<const char*>(item.second->data()),item.second->size());
            if(!file) throw std::runtime_error("Cannot write received record capture");
        }
        std::ofstream reference("tx-records.bin",std::ios::binary);
        reference.write(reinterpret_cast<const char*>(bytes.data()),bytes.size());
        if(!reference) throw std::runtime_error("Cannot write terminal comparison records");
    }
    std::ofstream out(label+".json");
    out<<"{\"name\":\""<<label<<"\",\"n\":"<<Codec::N<<",\"k\":"<<Codec::K
       <<",\"frames\":"<<FRAMES<<",\"words\":"<<WORDS<<",\"coded_bits\":"<<WORDS*Codec::N
       <<",\"application_bits\":"<<FRAMES*APP*8<<",\"payload_bytes_per_frame\":"<<APP
       <<",\"maximum_integer_payload_bytes_per_frame\":"<<total_info/FRAMES/8-12
       <<",\"information_padding_bits\":"<<total_info-frame_bits
       <<",\"hard_errors_before_quantization\":"<<pre<<",\"hard_errors_after_quantization\":"<<post
       <<",\"zero_llrs\":"<<zeros<<",\"invalid_words\":"<<std::count(valid.begin(),valid.end(),0)
       <<",\"undetected_wrong_words\":"<<false_valid<<",\"information_bit_errors\":"<<info_errors
       <<",\"crc_failed_frames\":"<<crc_fail<<",\"sequence_failed_frames\":"<<seq_fail
       <<",\"corrupt_payload_frames_before_crc\":"<<corrupt_frames<<",\"crc_missed_corrupt_payload_frames\":"<<crc_misses
       <<",\"wrong_payload_bits_passing_crc_alone\":"<<missed_bits<<",\"frames_rejected_by_fec\":"<<code_rejects
       <<",\"delivered_corrupt_frames\":"<<delivered_corrupt
       <<",\"delivered_frames\":"<<accepted<<",\"known_application_errors\":"<<app_errors
       <<",\"delivered_application_errors\":"<<delivered_errors<<",\"iteration_histogram\":{";
    bool comma=false;
    for(auto kv:histogram) {if(comma) out<<',';comma=true;out<<'"'<<kv.first<<"\":"<<kv.second;}
    out<<"}}\n";
}
template<class Codec>
static void measure(Codec& codec,const Bits& bytes,double sigma,const std::string& label,unsigned noise_seed) {
    measure_observed(codec,bytes,sigma,label,noise_seed,[](int,const Bits&,const Soft&,const DecodeResult&){});
}

static void component_tests() {
    Bch2 bch(8,0x11d,true);
    Bits msg(256);
    std::mt19937 rng(0xb2a);
    for(int j=16;j<255;++j) msg[j]=rng()&1;
    bch.encode(msg.data(),256);
    if(bch.syndrome(msg.data(),256)) throw std::logic_error("BCH encoder");
    for(int i=0;i<256;++i) for(int j=-1;j<i;++j) {
        Bits received=msg;received[i]^=1;if(j>=0)received[j]^=1;
        if(!bch.correct(received.data(),256) || received!=msg) throw std::logic_error("t<=2 exhaustive repair");
    }
    Bch2 outer(10,0x409,false);
    for(int n:{1023,QcBch::INNER_K%1023}) {
        Bits ref(n);for(int i=20;i<n;++i) ref[i]=rng()&1; outer.encode(ref.data(),n);
        if(outer.syndrome(ref.data(),n)) throw std::logic_error("Shortened outer parity");
        Bits x=ref;x[0]^=1;x[n-1]^=1;
        if(!outer.correct(x.data(),n) || x!=ref) throw std::logic_error("Shortened outer endpoints");
    }
}
static void product_stress(Product256& product) {
    std::ofstream out("stress.json");out<<"[";
    bool comma=false;
    for(int side: {3,4,6}) for(int confidence: {1,7}) {
        Soft llr(Product256::N,7);
        for(int i=0;i<side;++i) for(int j=0;j<side;++j)
            llr[(33+i*11)*256+42+j*13]=-confidence;
        auto d=product.decode(llr);
        int errors=std::count(d.info.begin(),d.info.end(),1);
        if(comma) out<<',';comma=true;
        out<<"{\"square\":"<<side<<",\"wrong_magnitude\":"<<confidence<<",\"valid\":"<<int(d.valid)
           <<",\"information_errors\":"<<errors<<",\"iterations\":"<<d.iterations<<"}";
    }
    out<<"]\n";
}
class SpanProduct {
    Product256 codec{6,4,true,false,IntersectionMode::final_and_channel};
    Bch2 bch{8,0x11d,true};
public:
    static constexpr int K=Product256::K,N=Product256::N;
    unsigned attempted=0,certified=0;
    Bits encode(const Bits& info) const {return codec.encode(info);}
    DecodeResult decode(const Soft& llr) {
        Bits word,proposal;
        auto result=codec.decode(llr,nullptr,&word);
        if(result.valid) return result;
        ++attempted;
        if(!syndrome_span(word,bch,false,proposal).valid) return result;
        ++certified;
        result.valid=true;
        int i=0;
        for(int r=16;r<255;++r) for(int c=16;c<255;++c) result.info[i++]=proposal[r*256+c];
        return result;
    }
};

static void four_round_window() {
    Product256 codec(6,4,true,false,IntersectionMode::final_and_channel);
    const Bits records=make_records();
    for(int w=0;w<6;++w) {
        Bits info(Product256::K);
        for(int j=0;j<Product256::K;++j) {
            const int bit=w*Product256::K+j;
            info[j]=(records[bit/8]>>(7-bit%8))&1;
        }
        const auto encoded=codec.encode(info);
        Soft llr(Product256::N);
        for(int j=0;j<Product256::N;++j) llr[j]=encoded[j]?-7:7;
        for(int i=0;i<4;++i) for(int j=0;j<4;++j) llr[(33+11*i)*256+42+13*j]*=-1;
        IntersectionTrace trace;
        const auto decoded=codec.decode(llr,&trace);
        if(!decoded.valid || decoded.iterations!=4 || !trace.channel_repaired || decoded.info!=info)
            throw std::logic_error("Expected six valid four-round words");
        const std::string stem="window-"+std::to_string(w);
        std::ofstream soft(stem+".llr",std::ios::binary),decoded_info(stem+".info",std::ios::binary),status(stem+".status");
        soft.write(reinterpret_cast<const char*>(llr.data()),llr.size());
        decoded_info.write(reinterpret_cast<const char*>(decoded.info.data()),decoded.info.size());
        status<<"1 4\n";
        if(!soft || !decoded_info || !status) throw std::runtime_error("Four-round window output");
    }
    std::ofstream reference("tx-records.bin",std::ios::binary);
    reference.write(reinterpret_cast<const char*>(records.data()),records.size());
    if(!reference) throw std::runtime_error("Four-round terminal reference");
}
static void encode_test_word() {
    std::ifstream input("information.bin",std::ios::binary);
    Bits information(Product256::K);
    input.read(reinterpret_cast<char*>(information.data()),information.size());
    if(!input || input.peek()!=std::ifstream::traits_type::eof() ||
       std::any_of(information.begin(),information.end(),[](uint8_t bit){return bit>1;}))
        throw std::runtime_error("Expected one product word of unpacked information bits");
    Product256 encoder;
    const auto word=encoder.encode(information);
    std::ofstream output("encoded.bin",std::ios::binary);
    output.write(reinterpret_cast<const char*>(word.data()),word.size());
    if(!output) throw std::runtime_error("Could not write the encoded control word");
}
static void encode_output_superframe() {
    const auto records=make_records();
    std::ofstream reference("superframe-records.bin",std::ios::binary);
    reference.write(reinterpret_cast<const char*>(records.data()),records.size());
    std::ofstream coded("superframe-codewords.bin",std::ios::binary);
    Product256 encoder;
    std::mt19937 fill(0x60652);
    for(int w=0;w<WORDS;++w) {
        Bits info(Product256::K);
        for(int j=0;j<Product256::K;++j) {
            const unsigned index=w*Product256::K+j;
            info[j]=index<records.size()*8?(records[index/8]>>(7-index%8))&1:fill()&1;
        }
        const auto word=encoder.encode(info);
        std::array<uint8_t,Product256::N/8> packed{};
        for(int j=0;j<Product256::N;++j) packed[j/8]|=uint8_t(word[j]<<(j%8));
        coded.write(reinterpret_cast<const char*>(packed.data()),packed.size());
    }
    if(!reference || !coded) throw std::runtime_error("Could not write the encoded superframe");
}
int main(int argc,char** argv) {
    try {
        if(argc==2 && std::string(argv[1])=="--encoded-superframe") {encode_output_superframe();return 0;}
        if(argc==2 && std::string(argv[1])=="--encode-word") {encode_test_word();return 0;}
        if(argc==2 && std::string(argv[1])=="--four-round-window") {four_round_window();return 0;}
        const bool refined=argc==4 && std::string(argv[2])=="refined";
        const bool sweep=argc==5 && std::string(argv[2])=="product";
        const bool release=(argc==5 || argc==6) && std::string(argv[2])=="release";
        if(argc!=2 && !refined && !sweep && !release)
            throw std::invalid_argument("Usage: wp2_fec sigma [refined seed | product seed weak_bits | release seed flat/taper/span [payload_seed]]");
        double sigma=std::stod(argv[1]);
        if(!(sigma>0 && sigma<2)) throw std::invalid_argument("sigma");
        component_tests();
        const unsigned noise_seed=argc>=4?unsigned(std::stoul(argv[3])):0x2bc141;
        if(release && std::string(argv[4])!="flat" && std::string(argv[4])!="taper" && std::string(argv[4])!="span")
            throw std::invalid_argument("Unknown Chase schedule");
        Product256 product(sweep?std::stoi(argv[4]):6,4,refined || sweep || release,
                           release && std::string(argv[4])=="taper",
                           release?IntersectionMode::final_and_channel:IntersectionMode::none);
        auto frames=argc==6?make_records(unsigned(std::stoul(argv[5]))):make_records();
        if(release && std::string(argv[4])=="span") {
            SpanProduct extended;
            measure(extended,frames,sigma,"product",noise_seed);
            std::ofstream counters("span-counters.json");
            counters<<"{\"attempted\":"<<extended.attempted<<",\"certified\":"<<extended.certified<<"}\n";
            return 0;
        }
        if(sweep || release) {
            measure(product,frames,sigma,"product",noise_seed);
            return 0;
        }
        QcBch qc(6,refined);
        qc.save_graph("qc-base.txt");
        product_stress(product);
        measure(product,frames,sigma,"product",noise_seed);
        measure(qc,frames,sigma,"qc_bch",noise_seed);
        return 0;
    } catch(const std::exception& e) {std::cerr<<e.what()<<std::endl;return 1;}
}

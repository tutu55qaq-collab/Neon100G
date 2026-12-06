// Exercise the allocated RAM addresses in clock order. All idle slots
// overwrite their addresses with poison, just as a circulating full fabric
// could replace the value with an unrelated codeword.
#include "../neon100g/fec/qc_ldpc.hpp"
#include <array>
#include <cstdint>
#include <iostream>
#include <stdexcept>

namespace {
#ifndef NEON_QC_VISIT
#define NEON_QC_VISIT 1176
#endif
constexpr int checks=7424, pins=checks*29, words=3, turns=7, visit=NEON_QC_VISIT;
constexpr int empty=-1;
using State=std::uint64_t;
constexpr State invalid_state=~State(0);
int bound(int x) {return std::max(-31,std::min(31,x));}
int rank_of(int m) {return std::min(7,(3*m+2)/4);}
int signed6(int packed,int j) {int x=(packed>>(6*j))&63;return x<32?x:x-64;}
void require(bool ok,const char* message) {if(!ok) throw std::runtime_error(message);}
template<class T> void read_exact(std::istream& file,T* dst,std::size_t n) {
    file.read(reinterpret_cast<char*>(dst),sizeof(T)*n);require(bool(file),"short fixture");
}
struct Pin {int var,read_port,early,write_port,late,first,last;};
struct Check {int tick,unit;};
struct Port {int kind;std::array<std::array<int,3>,84> address;};
struct Read {int pin,turn_offset;};
struct Fixture {
    int cells;
    std::vector<Port> ports;
    std::vector<Pin> edges=std::vector<Pin>(pins);
    std::vector<Check> slots=std::vector<Check>(checks);
    std::array<std::vector<int>,visit> issues;
    std::array<std::vector<Read>,visit> reads;
    std::array<std::vector<signed char>,words> input;
    std::array<std::vector<unsigned char>,words> terminal;
    std::array<int,words> expected_stops;
    Fixture() {
        std::ifstream geometry("geometry.bin",std::ios::binary);
        int count;read_exact(geometry,&cells,1);read_exact(geometry,&count,1);
        require((count==2530 || count==2548) && cells>0,"wrong topology size");ports.resize(count);
        for(auto& port:ports) {
            read_exact(geometry,&port.kind,1);
            for(auto& row:port.address) read_exact(geometry,row.data(),3);
        }
        static_assert(sizeof(Pin)==7*4 && sizeof(Check)==2*4,"fixture storage");
        read_exact(geometry,slots.data(),checks);read_exact(geometry,edges.data(),pins);
        for(int c=0;c<checks;++c) {
            issues.at(slots[c].tick).push_back(c);
            for(int k=29*c;k<29*c+29 && edges[k].var>=0;++k) {
                int t=slots[c].tick-edges[k].early;
                reads.at((t+visit)%visit).push_back({k,t<0?-1:0});
            }
        }
        std::ifstream soft("channel.bin",std::ios::binary),outer("outer.bin",std::ios::binary),ordered("ordered.bin",std::ios::binary);
        const std::array<int,3> ids={{0,5,1}};
        for(int j=0;j<words;++j) {
            input[j].resize(65536);soft.seekg(ids[j]*65536);read_exact(soft,input[j].data(),65536);
            terminal[j].resize(58112);outer.seekg(ids[j]*58112);read_exact(outer,terminal[j].data(),58112);
            unsigned char n;ordered.seekg(ids[j]);read_exact(ordered,&n,1);expected_stops[j]=n;
        }
    }
};

// Independent scalar reference explicitly excludes each edge when finding
// its minimum. It uses natural variable addresses and one message per edge.
std::vector<signed char> scalar(const Fixture& f) {
    std::vector<signed char> out(turns*words*pins);
    for(int j=0;j<words;++j) {
        auto values=f.input[j];std::vector<signed char> messages(pins);
        for(int t=0;t<turns;++t) for(int c=0;c<checks;++c) {
            int q[29],degree=0;
            for(;degree<29 && f.edges[29*c+degree].var>=0;++degree) {
                int k=29*c+degree;q[degree]=values[f.edges[k].var]-messages[k];
            }
            for(int e=0;e<degree;++e) {
                int magnitude=100,sign=0;
                for(int other=0;other<degree;++other) if(other!=e) {
                    magnitude=std::min(magnitude,std::abs(q[other]));sign^=q[other]<0;
                }
                int k=29*c+e;
                messages[k]=static_cast<signed char>(sign?-rank_of(magnitude):rank_of(magnitude));
                values[f.edges[k].var]=static_cast<signed char>(bound(q[e]+messages[k]));
                out[(t*words+j)*pins+k]=values[f.edges[k].var];
            }
        }
    }
    return out;
}

struct Minima {int first,second,index;unsigned signs;};
Minima unpack(State packed,int degree) {
    int rank=(packed>>5)&31,a=0,b=0,index=31;
    if(rank==28) a=b=packed&7;
    else {
        b=1;while(b*(b+1)/2<=rank) ++b;
        a=rank-b*(b-1)/2;index=packed&31;
    }
    unsigned signs=static_cast<unsigned>(packed>>10);
    if(degree==29) signs|=unsigned(__builtin_parity(signs))<<28;
    return {a,b,index,signs};
}
State compress(int a,int b,int index,unsigned signs) {
    int rank=a==b?28:b*(b-1)/2+a;
    return (State(signs&0xfffffff)<<10)|(rank<<5)|(a==b?a:index);
}
struct Model {
    const Fixture& f;
    std::vector<signed char> ref;
    std::vector<int> memory,received,read_bus;
    std::array<std::vector<int>,64> writes;
    std::vector<State> state_store=std::vector<State>(2048*267,invalid_state);
    std::array<std::array<State,267>,16> state_writes;
    std::vector<signed char> signs=std::vector<signed char>(turns*words*65536,-1);
    std::ofstream rtl_trace;
    bool independent;
    const std::array<int,words> starts;
    long long comparisons=0,old_feedback=0,memory_ticks=0;
    explicit Model(const Fixture& fixture,bool trace,bool stagger=false):f(fixture),ref(scalar(f)),memory(f.cells,empty),
        received(pins,empty),read_bus(f.ports.size(),empty),independent(stagger),
        starts(stagger?std::array<int,3>{{0,2,1}}:std::array<int,3>{{0,0,0}}) {
        if(trace) {rtl_trace.open("rtl-events.bin",std::ios::binary);require(bool(rtl_trace),"cannot write RTL events");}
        for(auto& q:writes) q.assign(f.ports.size(),empty);
        for(auto& q:state_writes) q.fill(invalid_state);
    }
    void memory_clock(int t) {
        auto& incoming=writes[t%64];int phase=t%84,epoch=t/84;
        for(int i=0;i<int(f.ports.size());++i) {
            const auto& port=f.ports[i];
            auto row=port.address[phase];
            int wa,ra;
            if(port.kind) {
                int stride=port.kind==1?4:2,mask=port.kind==1?2047:511;
                require(row[1]>0 && row[1]<=mask,"shared-port reader collided with its writer");
                wa=row[0]+stride*(t&mask);ra=row[0]+stride*((t-row[1])&mask);
            } else {
                int offset=(epoch-row[1])%row[2];if(offset<0) offset+=row[2];
                wa=ra=row[0]+offset;
            }
            read_bus[i]=memory.at(ra);memory.at(wa)=incoming[i];incoming[i]=empty;
        }
        auto& next=state_writes[t%16];
        for(int lane=0;lane<267;++lane) {
            state_store[(t&2047)*267+lane]=next[lane];next[lane]=invalid_state;
        }
        ++memory_ticks;
    }
    void read_inputs(int t) {
        int cycle=t/visit,phase=t%visit;
        for(auto read:f.reads[phase]) {
            int pass_slot=cycle-read.turn_offset;
            const auto& edge=f.edges[read.pin];
            bool needed=false;
            for(int start:starts) {
                int turn=pass_slot-start;
                needed|=turn>=0 && turn<turns && (turn>0 || !edge.first);
            }
            if(!needed) continue;
            require(read_bus[edge.read_port]!=empty,"RAM returned an overwritten or uninitialized posterior");
            received[read.pin]=read_bus[edge.read_port];
        }
    }
    void issue(int t,int c) {
        int pass_slot=t/visit,unit=f.slots[c].unit,degree=0,active=0,first_bits=0;
        while(degree<29 && f.edges[29*c+degree].var>=0) ++degree;
        int bundle[29]={};
        for(int j=0;j<words;++j) {
            int turn=pass_slot-starts[j];
            if(turn<0 || turn>=turns) continue;
            active|=1<<j;if(!turn) first_bits|=1<<j;
            int lane=3*unit+j;
            State previous=state_store[((t-visit+8)&2047)*267+lane];
            require(!turn || previous!=invalid_state,"invalid local state return");
            Minima old=turn?unpack(previous,degree):Minima{0,0,31,0};
            int q[29],first=8,second=8,minimum=0;unsigned negative=0;
            for(int e=0;e<degree;++e) {
                int k=29*c+e;const auto& edge=f.edges[k];
                require((!turn && edge.first) || received[k]!=empty,"operand not available at issue");
                int p=!turn && edge.first?f.input[j][edge.var]:signed6(received[k],j);
                int msg=e==old.index?old.second:old.first;
                q[e]=p-((old.signs>>e&1)?-msg:msg);
                negative|=unsigned(q[e]<0)<<e;
                int m=rank_of(std::abs(q[e]));
                if(m<first) {second=first;first=m;minimum=e;} else second=std::min(second,m);
            }
            unsigned signs_out=negative^(__builtin_parity(negative)?((1u<<degree)-1):0);
            auto& next_state=state_writes[(t+8)%16][lane];
            require(next_state==invalid_state,"two check states written by one lane");
            next_state=compress(first,second,minimum,signs_out);
            old_feedback+=turn!=0;
            for(int e=0;e<degree;++e) {
                int k=29*c+e;const auto& edge=f.edges[k];
                int m=e==minimum?second:first,v=bound(q[e]+((signs_out>>e&1)?-m:m));
                require(v==ref[(turn*words+j)*pins+k],"scheduled edge differs from leave-one-out scalar decode");
                bundle[e]|=(v&63)<<(6*j);++comparisons;
                if(edge.last) {
                    auto& hard=signs[(turn*words+j)*65536+edge.var];
                    require(hard==-1,"duplicate terminal sign");hard=v<0;
                }
            }
        }
        if(!active) return;
        for(int e=0;e<degree;++e) {
            int k=29*c+e;const auto& edge=f.edges[k];
            auto& target=writes[(t+8+edge.late)%64][edge.write_port];
            require(target==empty,"two writes to one physical posterior field");
            target=bundle[e];received[k]=empty;
        }
        if(rtl_trace.is_open()) {
            int record[63]={t,unit,degree,independent?active:int(first_bits!=0)};
            if(independent) record[4]=first_bits;
            int header=independent?5:4;
            for(int e=0;e<degree;++e) {
                const auto& edge=f.edges[29*c+e];
                if(edge.first) for(int j=0;j<words;++j) if(first_bits>>j&1)
                    record[header+e]|=(f.input[j][edge.var]&63)<<(6*j);
                record[header+29+e]=bundle[e];
            }
            rtl_trace.write(reinterpret_cast<const char*>(record),sizeof(int)*(header+58));require(bool(rtl_trace),"failed to write RTL events");
        }
    }
    void run() {
        const int pass_slots=turns+*std::max_element(starts.begin(),starts.end());
        for(int t=0;t<visit*pass_slots+42;++t) {
            memory_clock(t);read_inputs(t);
            if(t/visit<pass_slots) for(int c:f.issues[t%visit]) issue(t,c);
        }
        neon::Bch2 outer(10,0x409,false);
        int hard_bits=0;std::array<int,3> stopped{};
        for(int j=0;j<words;++j) for(int turn=0;turn<turns;++turn) {
            if(stopped[j]) continue;
            auto s=signs.begin()+(turn*words+j)*65536;
            require(std::find(s,s+65536,-1)==s+65536,"missing terminal sign");
            bool zero=true;
            for(int c=0;c<checks && zero;++c) {
                int parity=0;
                for(int e=0;e<29 && f.edges[29*c+e].var>=0;++e) parity^=s[f.edges[29*c+e].var];
                zero=parity==0;
            }
            if(zero || turn>=5) {
                neon::Bits bits(58112);
                for(int k=0;k<58112;++k) bits[k]=s[(257*k)%58112];
                bool stop=zero || turn==6;
                if(!stop) {
                    stop=true;
                    for(int k=0;k<58112;k+=1023) if(outer.syndrome(bits.data()+k,std::min(1023,58112-k))) {stop=false;break;}
                }
                if(stop) {
                    require(f.terminal[j]==bits,"terminal BCH inputs differ from independent receiver");
                    stopped[j]=turn+1;hard_bits+=58112;
                }
            }
        }
        require(stopped==f.expected_stops && comparisons==212480LL*turns*words,"missing AWGN checks or wrong stopping decision");
        std::ofstream out("observed.json");
        out<<"{\"word_indices\":[0,5,1],\"iterations\":["<<stopped[0]<<','<<stopped[1]<<','<<stopped[2]
           <<"],\"evaluated_iterations_per_word\":7,\"physical_clock_steps\":"<<memory_ticks
           <<",\"physical_18bit_port_cycles\":"<<memory_ticks*f.ports.size()
           <<",\"checked_scalar_edge_updates\":"<<comparisons<<",\"noninitial_local_state_reads\":"<<old_feedback
           <<",\"checked_terminal_outer_bits\":"<<hard_bits<<",\"errors\":0,\"application_port_measured\":false}\n";
    }
};
}
int main(int argc,char** argv) {
    try {
        std::string mode=argc==2?argv[1]:"";
        require(argc<=2 && (mode.empty() || mode=="--rtl-trace" || mode=="--independent-trace"),"unknown argument");
        Fixture fixture; Model model(fixture,argc==2,mode=="--independent-trace");model.run();
    }
    catch(const std::exception& e) {std::cerr<<e.what()<<'\n';return 1;}
}

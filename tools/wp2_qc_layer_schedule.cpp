// Schedule the 7424 frozen lifted checks. A candidate changes only row visit
// order and lift rotations. The parity matrix and transmitted word stay fixed.
#include <algorithm>
#include <array>
#include <fstream>
#include <iostream>
#include <numeric>
#include <random>
#include <stdexcept>
#include <vector>

struct Edge { int column, shift; };
struct Choice { int start, row, rotation; };
struct Trial {
    std::array<int,29> rows{}, starts{}, rotations{};
    int m=0, last_write=0, wrap=0;
};
using Graph=std::array<std::vector<Edge>,29>;

Trial schedule(const Graph& graph,int m,int first_row,std::mt19937& rng,bool natural) {
    int phase[256],lead[256]={};
    for(int i=0;i<256;++i) phase[i]=21*(i/64)+std::min(20,(i%64)/3);
    for(int s=0;s<256;++s) for(int z=0;z<256;++z)
        lead[s]=std::max(lead[s],phase[(z+s)&255]-phase[z]);
    int previous[256],previous_shift[256]={},opening[256],opening_shift[256]={},used_helpers[21]={};
    std::fill(previous,previous+256,-1);std::fill(opening,opening+256,-1);
    bool visited[29]={};
    Trial trial;trial.m=m;
    for(int p=0;p<29;++p) {
        Choice best{1000000,0,0};int ties=0;
        for(int r=0;r<29;++r) {
            if(visited[r] || (natural && r!=p) || (p==0 && r!=first_row)) continue;
            int earliest[256]={};
            for(auto edge:graph[r]) {
                int o=previous[edge.column];if(o<0) continue;
                int offset=m*(edge.shift-previous_shift[edge.column])-trial.rotations[o];
                for(int rot=0;rot<256;++rot)
                    earliest[rot]=std::max(earliest[rot],trial.starts[o]+9+lead[(offset+rot)&255]);
            }
            for(int rot=0;rot<(p?256:1);++rot) {
                int t=earliest[rot];
                while(used_helpers[(t+20)%21]>=2) ++t;
                if(t<best.start) {best={t,r,rot};ties=1;}
                else if(t==best.start && rng()%unsigned(++ties)==0) best={t,r,rot};
            }
        }
        trial.rows[p]=best.row;trial.starts[p]=best.start;trial.rotations[p]=best.rotation;
        used_helpers[(best.start+20)%21]++;visited[best.row]=true;
        trial.last_write=std::max(trial.last_write,best.start+91);
        for(auto e:graph[best.row]) {
            if(previous[e.column]<0) {opening[e.column]=p;opening_shift[e.column]=e.shift;}
            previous[e.column]=p;previous_shift[e.column]=e.shift;
        }
    }
    for(int c=0;c<256;++c) {
        int a=previous[c],b=opening[c];if(a<0 || b<0) throw std::logic_error("missing variable");
        int skew=(m*(opening_shift[c]-previous_shift[c])-trial.rotations[a]+trial.rotations[b])&255;
        trial.wrap=std::max(trial.wrap,trial.starts[a]+9+lead[skew]-trial.starts[b]);
    }
    return trial;
}

int main(int argc,char** argv) {
    Graph graph;std::ifstream in("incidence.txt");
    for(auto& row:graph) {
        int n;if(!(in>>n) || n<28 || n>29) return 2;
        for(int e=0;e<n;++e) {Edge v;if(!(in>>v.column>>v.shift)) return 2;row.push_back(v);}
    }
    int count=argc>1?std::stoi(argv[1]):4096;bool natural=argc>2;
    Trial best;int score=1000000;std::mt19937 rng(267291604);
    auto list=[](const std::array<int,29>& x) {
        std::cout<<'[';for(int j=0;j<29;++j) std::cout<<(j?",":"")<<x[j];std::cout<<']';
    };
    for(int i=0;i<count;++i) {
        auto t=schedule(graph,2*(i%128)+1,natural?0:int(rng()%29),rng,natural);
        int value=std::max(t.last_write+8,t.wrap);
        if(value<score) {best=t;score=value;}
    }
    std::cout<<"{\"lift_multiplier\":"<<best.m<<",\"last_write\":"<<best.last_write
             <<",\"minimum_wrap\":"<<best.wrap<<",\"rows\":";
    list(best.rows);std::cout<<",\"starts\":";list(best.starts);std::cout<<",\"rotations\":";list(best.rotations);std::cout<<"}\n";
    return 0;
}

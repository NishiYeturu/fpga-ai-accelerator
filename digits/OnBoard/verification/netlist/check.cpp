#include <cstdlib>
#include <cstdio>
#include <vector>
#include <cstdint>
#include <cstring>
using namespace std;
int tick(int rx, int rst=0, int data=-2, int down=0);
int leds(); void setup();
unsigned pixels[368*64],digits[368],scores[368*10];
void read(const char* name,unsigned *p,int n){
    FILE* f=fopen(name,"r");if(!f){printf("missing %s\n",name);exit(2);}
    for(int i=0;i<n;i++)if(fscanf(f,"%x",&p[i])!=1)exit(3);
    fclose(f);
}
void sum(vector<int>&p){int x=0; for(int v:p)x^=v; p.push_back(x);}
void check(int base, int n, bool verbose, bool serial, int bad=0){
    vector<int> cmd{(verbose?0xE0:0xD0)+n},want{(verbose?0x60:0x70)+n,1656&255,1656>>8},got;
    for(int i=0;i<n*64;i++)cmd.push_back(pixels[64*base+i]);
    if(bad==2)cmd[3]=17;
    sum(cmd);if(bad==1)cmd.back()^=1;
    for(int j=0;j<n;j++)want.push_back(digits[base+j]);
    if(verbose)for(int j=0;j<10*n;j++)for(int b=0;b<4;b++)want.push_back((scores[10*base+j]>>(8*b))&255);
    sum(want);
    int before=leds();
    if(!serial){
        auto byte_sample=[&](int x){int b=tick(1,0,x);if(b>=0)got.push_back(b);};
        for(auto v:cmd){byte_sample(v);byte_sample(-1);}
        for(int i=0;i<2110;i++)byte_sample(-1);
    }else{
        int start=-1,at=0,word=0;
        auto bit_sample=[&](int r){
            int b=tick(r);
            if(start<0 && b==0){start=at;word=0;}
            if(start>=0 && (at-start)%100==50){
                int bit=(at-start)/100;
                if(bit==0 && b)exit(4);
                if(bit>0&&bit<9)word|=b<<(bit-1);
                if(bit==9){if(!b)exit(5);got.push_back(word);start=-1;}
            }
            at++;
        };
        for(int v:cmd)for(int k=0;k<10;k++)for(int t=0;t<100;t++)bit_sample(((v*2+512)>>k)&1);
        for(unsigned j=0;j<3000+1000*want.size();j++)bit_sample(1);
    }
    if(bad)want.clear();
    int expectedLed=bad?before:(0x8000|(1<<digits[base]));
    if(want!=got || leds()!=expectedLed){
        printf("FAIL base=%d N=%d verbose=%d serial=%d bad=%d leds=%x wantLed=%x bytes %d vs %d\n",base,n,verbose,serial,bad,leds(),expectedLed,(int)got.size(),(int)want.size());
        for(unsigned j=0;j<got.size()&&j<want.size();j++)if(got[j]!=want[j]){printf("First diff at byte %u: %02x vs %02x\n",j,got[j],want[j]);break;}
        for(auto v:got)printf("%02x ",v);puts("");
        exit(1);
    }
    if(!bad){
        for(int j=0;j<6;j++)tick(1,0,-2,1);
        if(leds()!=1656){printf("Unexpected cycle LED: %d\n",leds());exit(7);}
        for(int j=0;j<6;j++)tick(1);
    }
}
int main(int argc,char**argv){
    setbuf(stdout,nullptr);
    read("pixels.mem",pixels,368*64);read("scores.mem",scores,3680);read("predictions.mem",digits,368);
    setup();
    if(argc<=1||!strcmp(argv[1],"fast")){
        for(int i=0;i<368;i+=4)check(i,4,true,false);
        for(int i=0;i<4;i++){check(15+i,1,false,false);check(23+i,1,true,false);check(i,4,false,false);}
        check(2,1,false,false,1);check(3,4,true,false,2);check(8,4,true,false);
        puts("PASS at byte boundaries, 360 held-out and 8 directed images, 3680 scores, 4 modes, bad XOR, invalid pixel, recovery and cycle LEDs.");
    }
    if(argc<=1||!strcmp(argv[1],"pins")){
        setup();
        check(0,1,false,true);puts("PASS 1 image compact, UART pins, 1Mbaud");
        check(2,1,true,true);puts("PASS 1 detailed");
        check(360,4,false,true);puts("PASS 4 compact");
        check(364,4,true,true);puts("PASS 4 detailed");
    }
}

/* HOST micro-benchmark of the coherent receiver's inner loop (EXPERIMENTAL, research only; not part of any build).
 * Measures ns per symbol of: (a) the 256 shared branch correlations (256 x 10 complex MAC, float), (b) the full-state
 * add-compare-select (384 states x 4 branches) and (c) an M-algorithm variant (M survivors, 4M correlations + 4M ACS +
 * partial selection). Random data: it measures arithmetic cost, not decoding quality. Result is for the machine that
 * runs it (label it HOST or PI accordingly). Build: cc -O2 -o mlse_bench mlse_bench.c -lm */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <complex.h>
#define NW 256
#define SPS 10
#define NST 384
static float complex W[NW][SPS], r[SPS], Cc[NW];
static int preds[NST][4], widx[NST][4];
static float metric[NST], nm[NST];
static double now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+1e-9*t.tv_nsec;}
static void corr_all(void){for(int w=0;w<NW;w++){float complex a=0;for(int i=0;i<SPS;i++)a+=r[i]*conjf(W[w][i]);Cc[w]=a;}}
static void corr_some(const int *list,int n){for(int j=0;j<n;j++){int w=list[j];float complex a=0;for(int i=0;i<SPS;i++)a+=r[i]*conjf(W[w][i]);Cc[w]=a;}}
static void acs_full(void){for(int s=0;s<NST;s++){float best=-1e30f;for(int b=0;b<4;b++){float v=metric[preds[s][b]]+crealf(Cc[widx[s][b]]);if(v>best)best=v;}nm[s]=best;}memcpy(metric,nm,sizeof metric);}
static int cmpf(const void*a,const void*b){float x=*(float*)a,y=*(float*)b;return (x<y)-(x>y);}
int main(void){
  srand(1);
  for(int w=0;w<NW;w++)for(int i=0;i<SPS;i++)W[w][i]=cexpf(I*(rand()/(float)RAND_MAX*6.28f));
  for(int s=0;s<NST;s++)for(int b=0;b<4;b++){preds[s][b]=rand()%NST;widx[s][b]=rand()%NW;}
  for(int i=0;i<SPS;i++)r[i]=cexpf(I*(rand()/(float)RAND_MAX*6.28f));
  int N=200000;double t0,t1;volatile float sink=0;
  t0=now();for(int n=0;n<N;n++){corr_all();sink+=crealf(Cc[n&255]);}t1=now();
  printf("branch correlations (256 x 10 cMAC): %.0f ns/symbol\n",(t1-t0)/N*1e9);
  t0=now();for(int n=0;n<N;n++){acs_full();sink+=metric[n%NST];}t1=now();
  printf("full-state ACS (384 x 4):             %.0f ns/symbol\n",(t1-t0)/N*1e9);
  int Ms[]={8,16,32,64};
  for(int k=0;k<4;k++){int M=Ms[k];int list[256];int nl=4*M<256?4*M:256;for(int j=0;j<nl;j++)list[j]=rand()%NW;
    float tmp[NST];t0=now();
    for(int n=0;n<N;n++){corr_some(list,nl);for(int s=0;s<M*4&&s<NST;s++){float best=-1e30f;for(int b=0;b<4;b++){float v=metric[preds[s][b]]+crealf(Cc[widx[s][b]]);if(v>best)best=v;}nm[s]=best;}
      memcpy(tmp,nm,sizeof(float)*(M*4<NST?M*4:NST));qsort(tmp,M*4<NST?M*4:NST,sizeof(float),cmpf);sink+=tmp[0];}
    t1=now();printf("M-algorithm M=%2d (%3d corr, %3d ACS, sort): %.0f ns/symbol\n",M,nl,M*4,(t1-t0)/N*1e9);}
  printf("symbol rate 4800/s => budget 208333 ns/symbol per real-time channel\n");
  return 0;}

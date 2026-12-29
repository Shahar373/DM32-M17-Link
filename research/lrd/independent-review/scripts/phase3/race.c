// The dmr task (priority 5) preempts the radio task (4) at any instruction: a timer signal plays the first, main the second.
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>
#include "lrd_svc.h"
#include "lrd50.h"
static int16_t *tape; static long ntape, at; static volatile uint32_t ms, blocks, txs, pre; static volatile int inrad, sending;
static uint32_t rs=12345; static uint32_t rnd(void){ rs^=rs<<13; rs^=rs>>17; rs^=rs<<5; return rs; }
static uint32_t rm=777; static uint32_t rn(void){ rm^=rm<<13; rm^=rm>>17; rm^=rm<<5; return rm; }
static void dmr(int sig){ (void)sig; int e=0; (void)e; pre+=inrad;
  if(sending){ uint8_t d[33]; ms+=27; txs++; (void)lrd_svc_tx(d,132); return; }
  int gap=rnd()%200==0; if(at+256>ntape) at=0;
  lrd_svc_samples(tape+at,256,gap,ms*1000u); at+=256; ms+=32; blocks++; }
int main(int c,char**v){ double secs=atof(v[1]); FILE*f=fopen(v[2],"rb"); fseek(f,0,SEEK_END); ntape=ftell(f)/2; rewind(f); tape=malloc(ntape*2); if(fread(tape,2,ntape,f)!=(size_t)ntape) return 2; int nmsg=atoi(v[3]);
  if(c>4) rs=rm=(uint32_t)atoi(v[4])*2654435761u|1;
  static uint8_t want[64][53]; FILE*g=fopen(v[5],"rb"); if(fread(want,53,nmsg,g)!=(size_t)nmsg) return 2;
  uint32_t pair[2]={99,7654321}; struct sigaction sa={.sa_handler=dmr}; sigaction(SIGALRM,&sa,0);
  if(!lrd_svc_on(true,ms)) return 3;
  lrd_svc_peers(pair,2);
  int T=atoi(v[6]); struct itimerval it={{0,T},{0,T}}; setitimer(ITIMER_REAL,&it,0);
  time_t t0=time(0); uint32_t last0=0; uint64_t polls=0,sent=0,results[5]={0},shown=0,wrong=0,two=0,none=0,off=0,busylong=0; int open=0,on=1; uint32_t nexts=30000,nextc=0,nexto=900000,last=0,gapmax=0; (void)nextc; uint32_t lastsend=0;
  while(time(0)-t0<secs){ inrad=1; uint32_t n=ms; uint32_t since=n-last; last=n; if(since>gapmax) gapmax=since; lrd_svc_poll(n); lrd_note_t q; polls++;
    while(lrd_svc_take(&q)){ if(q.kind){ results[q.result]++; if(!open) two++; open=0; if(q.result==LRD_CONFIRMED) two+=1000000; }
      else { shown++; int ok=0; for(int i=0;i<nmsg;i++) ok|=!memcmp(q.bits,want[i],(q.nbits+7)/8); if(!ok){ wrong++; fprintf(stderr,"wrong: nbits %u pair %u msg %u poll came after %u ms, took %u ms; bytes ",q.nbits,q.pair,q.msg,since,ms-n); for(int i=0;i<53;i++) fprintf(stderr,"%02x",q.bits[i]); fprintf(stderr,"\n"); } } }
    unsigned b=lrd_svc_busy(); 
    if(b==1&&rn()%4==0) lrd_svc_normal_over(n,7,false,rn()&1);
    sending=(lrd_svc_busy()==2);
    if(!b&&on&&(int32_t)(n-nexts)>0){ nexts=n+20000+rn()%200000; uint8_t x[53]; for(int i=0;i<53;i++) x[i]=rn(); if(lrd_svc_send(n,5,7,x,72,30000,rn()&1)){ sent++; if(open) none++; open=1; lastsend=n; } }
    if(b&&n!=last0&&rn()%2000==0) lrd_svc_cancel(n); last0=n;
    if(open&&(int32_t)(ms-lastsend)>40000){ none++; open=0; }
    if((int32_t)(ms-nexto)>0){ nexto=ms+900000; int k=0; while(!lrd_svc_on(false,ms)&&k++<100000000){ sending=0; lrd_svc_poll(ms);} off++; while(lrd_svc_take(&q)) if(q.kind){ results[q.result]++; if(!open) two++; open=0; } if(open){ none++; open=0; } if(!lrd_svc_on(true,ms)) return 4; }
    inrad=0; }
  it.it_value.tv_usec=0; setitimer(ITIMER_REAL,&it,0);
  printf("{\"blocks\":%u,\"tx_chunks\":%u,\"preempted_radio_task\":%u,\"polls\":%llu,\"sent\":%llu,\"unknown\":%llu,\"not_sent\":%llu,\"confirmed_falsely_or_double\":%llu,\"without_result\":%llu,\"shown\":%llu,\"shown_wrong\":%llu,\"off_on\":%llu,\"longest_ms_between_polls\":%u}\n",blocks,txs,pre,(unsigned long long)polls,(unsigned long long)sent,(unsigned long long)results[3],(unsigned long long)results[4],(unsigned long long)two,(unsigned long long)none,(unsigned long long)shown,(unsigned long long)wrong,(unsigned long long)off,gapmax); return 0; }

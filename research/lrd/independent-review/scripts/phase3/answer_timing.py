"""How late may the two radio tasks poll before the answer misses its window? usage: answer_timing.py [tries]"""
import sys, ctypes as C
from review3 import *
import station as ST, build as B
from sim import R, receive, wave, spread
FM=ST.FORMATS
from concurrent.futures import ProcessPoolExecutor
class Slow(ST.Station):
    "polls on its own clock, every P ms, at a random phase; samples come by themselves"
    def setup(s,P,ph): s.P=P; s.nextp=s.ms+ph; return s
    def polls(s,upto):
        while s.nextp<=upto:
            k=s.ms; s.ms=s.nextp; s.poll(); s.ms=k; s.nextp+=s.P
            if s.busy==2 and not getattr(s,"tx_at",0): s.tx_at=s.nextp-s.P
    def block(s,x):
        x=np.ascontiguousarray(x,np.int16)
        s.l.lrd_svc_samples(x.ctypes.data_as(C.c_void_p),256,False,C.c_uint32(int(s.ms*1000)&0xffffffff))
        s.polls(s.ms+32); s.ms+=32
def one(a):
    P,key,seed=a; r=rng(seed,P,key)
    bits,fmt=((96,0),(176,1),(448,3))[seed%3]
    info=info_of(r,bits); m=number(info,3)
    # sender: the poll that sees OUT_OVER comes up to P late -> rebuild with a slow clock
    A2=Slow([PAIR],variant=V); assert A2.send(PAIR,m,info,30.,False)
    b=(C.c_uint8*33)(); T=0.
    while True:
        n=A2.l.lrd_svc_tx(b,132)
        if n<132: T+=n/4.8; break
        T+=27.5
    # true end of the burst on the air is T; the end was reported n/4.8 earlier
    t0=(T-n/4.8); A2.ms=t0; A2.setup(P,float(r.uniform(0,P)))
    # receiver
    z=wave(B.tones(FM,fmt,info,PAIR,m)); lead=.6
    lag=float(r.uniform(0,32))
    x=receive(R.Channel(40,**spread(r)).apply(z,r,lead+lag/1000,1.4),None,r)
    c=Slow([PAIR],variant=V); c.ms=-1000*lead-lag+100000; c.setup(P,float(r.uniform(0,P))); c.tx_at=0
    for i in range(0,x.size-255,256):
        c.block(x[i:i+256])
        if c.tx_at: break
    if not c.tx_at: return P,key,np.nan,0,len(c.notes)
    begin=c.tx_at-100000+(float(r.uniform(0,key)) if key else 0.)   # first tone leaves
    off=begin-T-550
    # sender listens: back in reception 30..60 ms after T
    s2=Slow
    back=float(r.uniform(30,60)); A2.polls(T+back); A2.ms=T+back
    y=receive(R.Channel(40,**spread(r)).apply(wave(B.answer(PAIR,m)),r,max(0,(begin-A2.ms)/1000),.8),None,r)
    for i in range(0,y.size-255,256):
        A2.block(y[i:i+256])
        if A2.notes: break
    if not A2.notes: A2.polls(31000.+P)
    return P,key,off,int(bool(A2.notes) and A2.notes[-1][3]==ST.CONFIRMED),len(c.notes)
if __name__=="__main__":
    N=int(sys.argv[1]); jobs=[(P,k,s) for P,k in ((10,0),(10,60),(32,60),(60,0),(60,30),(60,60),(100,60)) for s in range(N)]
    ST.library(variant=V); rows=[]
    with ProcessPoolExecutor(3) as ex: o=list(ex.map(one,jobs,chunksize=4))
    for P,k in dict.fromkeys(j[:2] for j in jobs):
        q=[z for z in o if z[:2]==(P,k)]; off=np.array([z[2] for z in q])
        rows.append(dict(poll_ms=P,keying_ms=k,off_ms=[round(float(np.nanmin(off))),round(float(np.nanmedian(off))),round(float(np.nanmax(off)))],confirmed=sum(z[3] for z in q),runs=len(q),shown=sum(z[4] for z in q)))
        print(f"poll {P:3} ms key 0..{k:2} ms: answer off by {np.nanmin(off):.0f}..{np.nanmax(off):.0f} ms (median {np.nanmedian(off):.0f}); confirmed {sum(z[3] for z in q)}/{len(q)}, shown {sum(z[4] for z in q)}")
    save("answer_timing",rows)

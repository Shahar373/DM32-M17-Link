"""Paired whole bursts through the C receiver (k9-tight) behind this review's own transmitter, channel and detectors. usage: paired.py sat|fine|other|fade RUNS WORKERS
sat: a discriminator that stops, exact along straight lines 2.6 us long. other: folding detectors, gain and deviation errors. fade: 1 Hz, S2's channel, new seeds, C variants against Python"""
import sys, time, json, pathlib
from review3 import *
import numpy as np, pathsim as P
from stop import limited
from concurrent.futures import ProcessPoolExecutor
import build as B
from sim import FORMATS, point
TW=2*np.pi
def signal_if(tones,cn0,r,scale=1.,lead=.8,tail=.4):
    FB=P.FB; ppm=r.uniform(-10,10)*1e-6; T=.02*(1+ppm); n=P.signal and __import__("scipy.fft").fft.next_fast_len(int((lead+tail+T*tones.size)*FB/12)+1)*12; t=np.arange(n)/FB
    k=np.floor((t-lead)/T).astype(int); on=(k>=0)&(k<tones.size)
    f=np.where(on,np.array([-300.,-100.,100.,300.])[tones[np.clip(k,0,tones.size-1)]]*scale,0)+r.uniform(-1000,1000)+r.uniform(-1,1)*t
    x=on*np.exp(1j*(TW*np.cumsum(f)/FB+r.uniform(0,TW)))
    s=np.sqrt(FB/10**(cn0/10)/2); x=x+s*(r.standard_normal(n)+1j*r.standard_normal(n))
    return P.signal.oaconvolve(x,H,"same")
H=P.signal.firwin(161,4150,window=("kaiser",7),fs=P.FB)
def det(z,kind,m,par):
    if kind!="sat": return P.det(z,kind,m,par)
    u=P.up(z,m); g=limited(u.real.copy(),u.imag.copy(),1/(m*P.FB),TW*par); return np.r_[g[0],g]*m*P.FB/TW
CASES=dict(sat={"no stop":("sat",16,0.),"300 kHz":("sat",16,3e5),"100 kHz":("sat",16,1e5),"50 kHz":("sat",16,5e4)},
 other={"no stop":("sat",8,0.),"sine, delay 10.4 us":("sin",4,0),"sine, delay 2.6 us":("sin",16,0),"XOR, delay 10.4 us":("tri",4,0),"product, no limiter":("cross",4,0),
        "gain -5 %":("gain",8,.95),"gain +5 %":("gain",8,1.05),"gain -10 %":("gain",8,.9),"gain +10 %":("gain",8,1.1),"sent deviation -10 %":("dev",8,.9),"sent deviation +10 %":("dev",8,1.1)})
LV=dict(sat=(20.7,21.3,21.9,22.6,23.5,25.,26.5),other=(20.,21.,22.,23.,24.5,27.,30.))
FMT=dict(sat=3,other=1)
def job(a):
    what,cn0,seed=a; r=np.random.default_rng([seed,int(cn0*10),777]); f=FMT[what]
    pair,msg=int(r.integers(1,1<<24)),int(r.integers(256)); info=r.integers(0,2,FORMATS[f][1]-24).astype(np.uint8)
    t=np.asarray(B.tones(FORMATS,f,info,pair,msg,"k9-tight")); st=r.bit_generator.state; z={}
    out={}
    for name,(kind,m,par) in CASES[what].items():
        sc=par if kind=="dev" else 1.
        if sc not in z: r.bit_generator.state=st; z[sc]=signal_if(t,cn0,r,sc)
        g=par if kind=="gain" else 1.
        y=P.audio(det(z[sc],"sat" if kind in("gain","dev") else kind,m,0. if kind in("gain","dev") else par),m)*5.8*g
        x=np.clip(np.round(y),-32768,32767).astype(np.int16)
        rx=B.Rx(FORMATS,"k9-tight"); e=rx.feed(np.r_[x,np.zeros(3000,np.int16)])
        out[name]=any((i:=rx.info(q,pair)) is not None and (i==info).all() for q in e if q.what==2)
    return out
def paired(o,lv,n,names,seed=1):
    r=np.random.default_rng(seed); at=lambda i,d=None: point(lv,[(o[j,:,i] if d is None else o[j,d[j],i]).mean() for j in range(len(lv))],n)
    dr=[r.integers(0,n,(len(lv),n)) for _ in range(300)]; b=np.array([[at(i,d) for i in range(len(names))] for d in dr]); rows=[]
    for i,k in enumerate(names):
        z=b[:,i]-b[:,0]; fin=np.isfinite(z)
        rows.append(dict(case=k,level90=round(at(i),2),cost_db=round(at(i)-at(0),2),lo=round(float(np.nanpercentile(z,2.5)),2) if fin.any() else None,hi=round(float(np.nanpercentile(z,97.5)),2) if fin.any() else None,runs=n,shares={str(c):round(float(o[j,:,i].mean()),3) for j,c in enumerate(lv)}))
    return rows
CASES["fine"]={k:CASES["sat"][k] for k in ("no stop","300 kHz","100 kHz")}; LV["fine"]=(21.,21.6,22.2,22.8,23.4,23.9,24.4); FMT["fine"]=FMT["sat"]   # closer steps where the curves climb
if __name__=="__main__":
    what,n,w=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]); t0=time.time()
    if what=="fade":
        import x15_fades as F
        F.TRY["k9-tight"]={}
        for v in F.TRY: B.lib(v)
        lv=(22.,24.,26.,28.,30.); names=["python",*F.TRY]
        with ProcessPoolExecutor(w) as ex: o=list(ex.map(F.job,[(c,1.,100000+s) for c in lv for s in range(n)],chunksize=4))
        fate=np.array([[q[k] for k in names] for q in o]).reshape(len(lv),n,len(names)); a=(fate==0).astype(float)
        rows=paired(a,lv,n,names); 
        for i,q in enumerate(rows): q["fates"]={f:round(float((fate[:,:,i]==j).mean()),4) for j,f in enumerate(F.FATE)}
    else:
        B.lib("k9-tight"); lv=LV[what]; names=list(CASES[what])
        limited(np.ones(3),np.ones(3),1.,1.)
        with ProcessPoolExecutor(w) as ex: o=list(ex.map(job,[(what,c,s) for c in lv for s in range(n)],chunksize=2))
        rows=paired(np.array([[q[k] for k in names] for q in o],float).reshape(len(lv),n,len(names)),lv,n,names)
    for q in rows: print(json.dumps(q))
    save({"sat":"saturation","fine":"saturation_fine","other":"detectors_and_scale","fade":"fading"}[what],rows,seconds=round(time.time()-t0)); print(round(time.time()-t0),"s")

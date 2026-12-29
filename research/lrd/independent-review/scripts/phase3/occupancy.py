"own burst begun at a random moment under a load of unrelated LRD traffic: lost share = share of time busy. k9-tight, fresh seeds"
import sys
from review3 import *
from concurrent.futures import ProcessPoolExecutor
from sim import B,FORMATS,R,receive,wave,spread
def job(a):
    gap,up,seed=a; r=np.random.default_rng([seed,int(gap),int(up+50),4242]); FS=R.FS
    f=int(r.choice([0,1,3])); mk=lambda f,p,m,i: wave(B.tones(FORMATS,f,i,p,m,"k9-tight"))
    z=np.zeros(int(75*FS),complex); t=float(r.exponential(gap)) if r.uniform()<.5 else 0.; t-=0; occ=[]
    while t<75:                                                   # others, one after the other, 30 dB-Hz each
        g=int(r.choice([0,1,3])); b=mk(g,int(r.integers(1000,1<<24)),int(r.integers(256)),r.integers(0,2,FORMATS[g][1]-24).astype(np.uint8)); a0=int(t*FS); b=b[:max(0,z.size-a0)]
        z[a0:a0+b.size]+=b*np.exp(2j*np.pi*r.uniform(-900,900)*np.arange(b.size)/FS); occ.append((t,t+b.size/FS)); t+=b.size/FS+3.4+float(r.exponential(gap))
    at=float(r.uniform(30,48)); i=r.integers(0,2,FORMATS[f][1]-24).astype(np.uint8); m=mk(f,77,5,i); a0=int(at*FS); m=m[:z.size-a0]
    z[a0:a0+m.size]+=10**(up/20)*m*np.exp(2j*np.pi*r.uniform(-900,900)*np.arange(m.size)/FS)
    x=receive(R.Channel(30.,drift=float(r.uniform(-1,1))).apply(z,r,0.,0.),None,r); rx=B.Rx(FORMATS,"k9-tight"); got=False; busy=False; since=None
    for q in rx.feed(x):
        if q.what==1: since=q.at/8000
        elif since is not None:
            busy|=since<at+1.<q.at/8000; since=None
        if q.what==2: got|=(k:=rx.info(q,77)) is not None and (k==i).all()
    return got,any(a<at<b for a,b in occ),sum(min(b,75)-a for a,b in occ)/75
if __name__=="__main__":
    n=int(sys.argv[1]); B.lib("k9-tight"); cases=[(g,u) for g in (300.,60.,15.) for u in (0.,10.)]
    with ProcessPoolExecutor(2) as ex: o=list(ex.map(job,[(*c,s) for c in cases for s in range(n)],chunksize=2))
    rows=[]
    for k,c in enumerate(cases):
        q=np.array(o[k*n:(k+1)*n],float); fr=q[:,1]==0; rows.append(dict(mean_pause_s=c[0],own_db=c[1],used=round(float(q[:,2].mean()),3),runs=n,begun_during_another=int((~fr).sum()),of_them_decoded=int(q[~fr,0].sum()),begun_on_free=int(fr.sum()),free_decoded=int(q[fr,0].sum()))); print(f"mean pause {c[0]:.0f} s, own burst {c[1]:+.0f} dB: channel used {q[:,2].mean():.0%}; decoded {q[:,0].mean():.0%} of {n}; begun while another was on the air: {int((~fr).sum())}, of them decoded {int(q[~fr,0].sum())}; begun on a free channel: {int(fr.sum())}, decoded {int(q[fr,0].sum())}")
    save("occupancy",rows)

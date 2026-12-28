# SPDX-License-Identifier: MIT
from lib import *
import sys,json,time
W5=lambda fd:fd
def base(m,tal,name,f0,q=None,k=K,**kw):
    p,_=equal(m['q'] if q is None else q,3600,k=k,U=1,**kw); z=np.exp(1j*p); tal.add(name,ser(mf(z,FA,f0),m['d'])); return z
def hpinv(q,hp,f0,leak=0.,k=K):
    from scipy.signal import lfilter
    # equalise first (zero-phase), then x = y*(s+wc)/(s+leak)
    Q=sf.rfft(q/k); f=sf.rfftfreq(len(q),1/FA); y=sf.irfft(Q*step(f,3500,200)/aud(f),len(q))
    c=np.pi*hp/FA; e=np.pi*leak/FA
    x,s=lfilter(np.array([1+c,-(1-c)])/(1+e),[1,-(1-e)/(1+e)],y,zi=[f0*(1-e)/(1+e)])
    ph=TP/FA*(np.cumsum(x)-.5*x); return np.exp(1j*ph)
def one(cn,f0,rng,tal,n=1000):
    A=dict(nsym=n,f0=f0); m=make(rng,cn,**A); d=m['d']
    tal.add('ref_a',ser(mf(m['r'],m['fs'],f0),d)); z=base(m,tal,'ref_c',f0)
    for g in (1,-1,2,-2,5,-5):
        z=base(m,tal,f'gain{g:+d}% nominal',f0,gain=1+g/100)
        if f0:
            tal.add(f'gain{g:+d}% offset scaled',ser(mf(z,FA,f0*(1+g/100)),d))
            tal.add(f'gain{g:+d}% offset half-scaled',ser(mf(z,FA,f0*(1+g/200)),d))
    for hp in (.05,.3,1,5):
        m=make(rng,cn,hp=hp,**A); d=m['d']
        base(m,tal,f'hp{hp} uncorrected',0.)
        tal.add(f'hp{hp} exact inverse',ser(mf(hpinv(m['q'],hp,f0),FA,f0),d))
        tal.add(f'hp{hp} exact inverse, no int16 clip',ser(mf(hpinv(m['c'],hp,f0),FA,f0),d))
        tal.add(f'hp{hp} inverse leak hp/10',ser(mf(hpinv(m['q'],hp,0.,hp/10),FA,0.),d))
        if hp<=1:
            for ce in (.9,1.1): tal.add(f'hp{hp} inverse, corner wrong x{ce}',ser(mf(hpinv(m['q'],hp*ce,f0),FA,f0),d))
    for bw in (1700,5000):
        m=make(rng,cn,bw=bw,**A); base(m,tal,f'bw{bw}',f0)
    for L in (5000,12000,20000):
        m=make(rng,cn,fdfun=lambda x:np.clip(x,-L,L),**A); base(m,tal,f'disc clipped +-{L}',f0)
    m=make(rng,cn,K=2*K,**A); base(m,tal,'2x counts/Hz (more int16 clip)',f0,k=2*K)
    m=make(rng,cn,**A); s=m['q'].std()
    for a in (.01,.03,.1): base(m,tal,f'extra white noise {a} rms',f0,q=m['q']+a*s*rng.standard_normal(len(m['q'])))
    # equaliser wrong: 0.5 dB / 1 dB tilt over 0-3 kHz
    f=sf.rfftfreq(len(m['q']),1/FA)
    for a in (.5,1,2): base(m,tal,f'eq error {a} dB at 3 kHz',f0,q=sf.irfft(sf.rfft(m['q'])*10**(a*np.minimum(f,3600)/3000/20),len(m['q'])))
    for ms in (1/8000,1/2000): # uncorrected allpass-like delay spread: 1st-order allpass 1 kHz etc
        a=(np.pi*1000-1/ms)/(np.pi*1000+1/ms); zz=np.exp(-1j*TP*f/FA); base(m,tal,f'uncorrected allpass {ms*1e3:.3f} ms',f0,q=sf.irfft(sf.rfft(m['q'])*(-(1-1j*TP*f*ms/2)/(1+1j*TP*f*ms/2)*-1),len(m['q'])))
out,f0,blocks=sys.argv[1],float(sys.argv[2]),int(sys.argv[3]); O={}
for cn in map(float,sys.argv[4].split(',')):
    t=time.time(); rng=np.random.default_rng([11,int(cn*10),int(f0)]); tal=Tally()
    for b in range(blocks): one(cn,f0,rng,tal)
    o=O[cn]=tal.out(cn); print(f'== {cn} f0={f0} {time.time()-t:.0f}s n={o["ref_c"]["n"]}')
    r=o['ref_c']['loss']
    for k,v in o.items(): print(f"  {k:38s} {v['ser']:.4f} loss {v['loss'] if v['loss'] is not None else np.nan:6.2f} vs ref_c {(v['loss'] or np.nan)-r:+6.2f} +- {v['loss_sd'] or np.nan:.2f}")
    json.dump(O,open(out,'w'),default=float)

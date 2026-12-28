# SPDX-License-Identifier: MIT
# AC-coupling test, integration done spectrally (sens.py used a crude trapezoid integrator there, which itself costs ~0.45 dB)
from lib import *
import sys,json,time
from scipy.signal import lfilter
def spec(x,U=1):
    N=len(x); mu=x.mean(); X=sf.rfft(x-mu); f=sf.rfftfreq(N,1/FA); X[1:]/=1j*TP*f[1:]; X[0]=0
    return TP*sf.irfft(X,N)+TP*mu*(np.arange(N)+.5)/FA
def eq(q): Q=sf.rfft(q/K); f=sf.rfftfreq(len(q),1/FA); return sf.irfft(Q*step(f,3500,200)/aud(f),len(q))
def hinv(y,hp,x0):
    c=np.pi*hp/FA; return lfilter([1+c,-(1-c)],[1,-1],y,zi=[x0])[0]
O={}
ENB=7425.
for f0 in (700.,0.):
  for cn in (22,24):
    ch=f0*(1-np.exp(-10**(cn/10)/ENB)); rng=np.random.default_rng([17,cn,int(f0)]); tal=Tally(); wander={}
    for b in range(int(sys.argv[1])):
        for hp in (0,.05,.3,1,5):
            m=make(rng,cn,1000,f0=f0,hp=hp,x0=ch); d=m['d']; y=eq(m['q']); yc=eq(m['c'])
            t=lambda k,x,o: tal.add(k,ser(mf(np.exp(1j*spec(x)),FA,o),d))
            if hp==0:
                t('no hp',y,f0); tal.add('no hp, trapezoid integrator',ser(mf(np.exp(1j*TP/FA*(np.cumsum(y)-.5*y)),FA,f0),d)); 
                tal.add('no hp, plain running sum',ser(mf(np.exp(1j*TP/FA*np.cumsum(y)),FA,f0),d)); continue
            t(f'hp{hp} uncorrected',y,f0-ch); x=hinv(y,hp,ch); t(f'hp{hp} exact inverse',x,f0)
            t(f'hp{hp} exact inverse, no clip',hinv(yc,hp,ch),f0)
            wander.setdefault(hp,[]).append(float(np.std((x-hinv(yc,hp,ch)).reshape(-1,2000).mean(1))))
            if hp<5:
                for ce in(.9,1.1): t(f'hp{hp} inverse corner x{ce}',hinv(y,hp*ce,ch),f0)
            # inverse started with wrong state (receiver does not know the offset): 5 Hz error
            t(f'hp{hp} exact inverse, 5 Hz start error',hinv(y,hp,ch+5),f0)
    o=O[f'{f0:.0f}/{cn}']=tal.out(cn); r=o['no hp']['loss']; print(f'== {cn} f0={f0} n={o["no hp"]["n"]} rms freq drift from clipping (Hz) { {k:round(float(np.mean(v)),2) for k,v in wander.items()} }')
    for k,v in o.items(): print(f"  {k:38s} {v['ser']:.4f} loss {v['loss']:.2f} rel {v['loss']-r:+.2f} +- {v['loss_sd'] or 0:.2f}")
    json.dump(O,open('hp.json','w'),default=float)

# SPDX-License-Identifier: MIT
from lib import *
import sys,json,time
# better receivers from 8k samples: band-limited amplitude recovery (alternating projections), blind gain
def gp(z,fs,bw,it,tw=300.):
    f=sf.fftfreq(len(z),1/fs); H=step(f,bw,tw)>0.02; A=np.ones(len(z)); u=z
    for _ in range(it):
        y=sf.ifft(sf.fft(u)*H); A=np.maximum((y*np.conj(z)).real,0); A/=np.sqrt(np.mean(A*A)); u=A*z
    return u
def soft_gain(q,g,f0):
    p,_=equal(q,3600,U=1,gain=g); m=mf(np.exp(1j*p),FA,f0); return np.mean(np.max(m,1)**2)
O={}
for cn in map(float,sys.argv[1].split(',')):
    rng=np.random.default_rng([13,int(cn*10)]); tal=Tally(); t=time.time(); gs=[]
    for b in range(int(sys.argv[2])):
        m=make(rng,cn,1000); d=m['d']; tal.add('a',ser(mf(m['r'],48000,0),d))
        zi=m['x']/abs(m['x']); tal.add('ideal limiter',ser(mf(zi,48000,0),d))
        for it in (1,5,30): tal.add(f'ideal limiter + amp recovery {it}',ser(mf(gp(zi,48000,3750,it),48000,0),d))
        for fm in (3600,3800):
            p,f=equal(m['q'],fm,U=4); z=np.exp(1j*p); tal.add(f'c {fm}',ser(mf(z,32000,0),d))
            for it in (1,3,10): tal.add(f'c {fm} + amp recovery {it}',ser(mf(gp(z,32000,3750,it),32000,0),d))
        # blind gain, true gain error +5 % in the recording; scan -8..+8 %
        G=np.arange(-10,11)/100; v=[soft_gain(m['q']*1.05,1/(1.05)*(1+g),0) for g in G]; gb=G[int(np.argmax(v))]; gs.append(float(gb))
        p,_=equal(m['q'],3600,U=1,gain=1+gb); tal.add('c 3600, blind gain (30 s block)',ser(mf(np.exp(1j*p),FA,0),d))
    o=O[cn]=tal.out(cn); O[cn]['gain_resid']=gs; print(f'== {cn} {time.time()-t:.0f}s gain residuals {gs}')
    for k,v in o.items():
        if k!='gain_resid': print(f"  {k:34s} n={v['n']} {v['ser']:.4f} loss {v['loss']:.2f} +- {v['loss_sd']:.2f}")
json.dump(O,open('alt.json','w'),default=float)

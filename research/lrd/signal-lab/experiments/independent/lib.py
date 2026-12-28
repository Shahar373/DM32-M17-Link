# SPDX-License-Identifier: MIT
"""Independent model: tone -> AWGN -> channel filter -> limiter/discriminator -> audio LPF -> 8k int16."""
import numpy as np, scipy.fft as sf
from math import comb
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq
TONES=np.array([-100.,-100/3,100/3,100.]); T=0.03; FA=8000; NSA=240; K=5.8; TP=2*np.pi
_f=[0,10,50,100,1000,2000,2500,3000,3300,3600,3800,4000]
_d=[.8,.8,.6,.6,0,-.1,-1.4,-4.1,-12.4,-32.8,-55,-80]
_p=PchipInterpolator(_f,_d)
def aud(f):
    f=np.abs(f); return np.where(f<=4000,10**(_p(np.minimum(f,4000))/20),1e-4*(f<6000))
def step(f,fc,w):  # raised-cosine edge, total width w, -6 dB (amplitude 0.5) at fc
    return np.clip(.5-.5*np.sin(np.pi*np.clip((np.abs(f)-fc)/w,-.5,.5)),0,1)
def theory(cn0):
    g=T*10**(np.asarray(cn0)/10); return sum((-1)**(k+1)*comb(3,k)/(k+1)*np.exp(-k/(k+1)*g) for k in (1,2,3))
def inv(ser): return brentq(lambda x:theory(x)-ser,-10,40) if 0<ser<.745 else np.nan
def make(rng,cn0,nsym,fs=48000,f0=0.,bw=3750.,tw=300.,hp=0.,noise=1.,sig=1.,data=None,fdfun=None,K=K,x0=None):
    sps=int(round(fs*T)); N=nsym*sps
    d=rng.integers(0,4,nsym) if data is None else data
    fi=np.repeat(TONES[d]+f0,sps)/fs
    ph=TP*(np.cumsum(fi)-fi+.5*fi)          # sample at centre of each interval: t=(n+1/2)/fs
    s2=10**(-cn0/10)*fs                      # complex noise variance, density N0
    n=(rng.standard_normal(N)+1j*rng.standard_normal(N))*np.sqrt(s2/2)
    r=sig*np.exp(1j*ph)+noise*n
    f=sf.fftfreq(N,1/fs)
    x=sf.ifft(sf.fft(r)*step(f,bw,tw))
    fd=np.angle(x*np.conj(np.roll(x,1)))*fs/TP   # belongs to t=n/fs (boundary between samples)
    if fdfun is not None: fd=fdfun(fd)
    if hp>0:                                  # analogue 1st-order HP, bilinear at fs
        from scipy.signal import lfilter
        c=np.pi*hp/fs; b=np.array([1,-1])/(1+c); a=[1,-(1-c)/(1+c)]
        x0=f0 if x0 is None else x0
        fd,_=lfilter(b,a,fd,zi=[-x0/(1+c)])    # settled on carrier offset
    F=sf.rfft(fd); ff=sf.rfftfreq(N,1/fs)
    # value at 8k-sample centres t=(m+1/2)/8000
    y=sf.irfft(F*aud(ff)*np.exp(1j*TP*ff*(.5/FA)),N)[::fs//FA]
    c=y*K
    q=np.clip(np.rint(c),-32768,32767)
    return dict(d=d,r=r,x=x,fd=fd,q=q,c=c,fs=fs,sps=sps,nsym=nsym,f0=f0)
def mf(z,fs,f0,tones=TONES,w=None):
    sps=int(round(fs*T)); t=(np.arange(sps)+.5)/fs
    Z=z.reshape(-1,sps)
    return np.abs(Z@np.exp(-1j*TP*np.outer(t,tones+f0)))
def equal(q,fmax=3600.,tw=200.,U=4,gain=1.,hpinv=0.,k=K,df=0.):
    """undo audio response (up to fmax), integrate spectrally, return phase at U*8k at sample centres"""
    N=len(q); Q=sf.rfft(q/k*gain); f=sf.rfftfreq(N,1/FA)
    G=step(f,fmax-tw/2,tw)/aud(f); Q=Q*G
    M=N*U; m=(Q[0].real/N)
    P=np.zeros(M//2+1,complex); 
    P[1:len(f)]=Q[1:]/(1j*TP*f[1:])
    # samples at t=(m+.5)/8k -> want (m'+.5)/(8k U)
    fu=sf.rfftfreq(M,1/(FA*U)); P*=np.exp(1j*TP*fu*(.5/(FA*U)-.5/FA))
    phi=TP*sf.irfft(P,M)*U
    t=(np.arange(M)+.5)/(FA*U)
    F=np.zeros(M//2+1,complex); F[:len(f)]=Q; F*=np.exp(1j*TP*fu*(.5/(FA*U)-.5/FA))
    return phi+TP*m*t, sf.irfft(F,M)*U
def ser(m,d,g=20): # guard symbols at block ends
    e=(np.argmax(m,1)!=d)[g:-g]; return e.sum(),len(e)
def near(v,d,lev,g=20):
    e=(np.argmin(np.abs(v[:,None]-lev[None]),1)!=d)[g:-g]; return e.sum(),len(e)
class Tally:
    def __init__(s): s.t={}
    def add(s,k,en):
        a=s.t.setdefault(k,[0,0]); a[0]+=int(en[0]); a[1]+=int(en[1])
    def out(s,cn0):
        o={}
        for k,(e,n) in s.t.items():
            p=e/n; sd=np.sqrt(max(p*(1-p),1e-12)/n); q=inv(p) if e else np.nan
            o[k]=dict(err=e,n=n,ser=p,sd=sd,loss=cn0-q if e else None,
              loss_sd=(inv(max(p-sd,1e-9))-inv(p+sd))/2 if e and p+sd<.745 else None)
        return o

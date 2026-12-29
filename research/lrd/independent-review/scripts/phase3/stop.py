"""A discriminator that stops at +-L, exact on straight lines between dense points of the signal. Written for this review; needs nothing of S1 or S2."""
import numpy as np
from numba import njit

@njit(cache=True)
def limited(re,im,T,L):
    "phase gained on straight lines between points T apart when the rate stops at +-L rad/s"
    out=np.empty(re.size-1)
    for i in range(re.size-1):
        ax,ay=re[i],im[i]; dx,dy=(re[i+1]-ax)/T,(im[i+1]-ay)/T
        c=ax*(ay+dy*T)-ay*(ax+dx*T); d=ax*(ax+dx*T)+ay*(ay+dy*T)
        tot=np.arctan2(c,d); q=dx*dx+dy*dy
        if L>0 and q>0:
            w=(ax*dy-ay*dx)/q; t0=-(ax*dx+ay*dy)/q; s=1. if w>0 else -1.; w=abs(w)
            if w>0 and w*L<1:                       # peak rate 1/w is above the stop
                h=np.sqrt(w/L-w*w); lo=max(0.,t0-h); hi=min(T,t0+h)
                if hi>lo: tot-=s*(np.arctan((hi-t0)/w)-np.arctan((lo-t0)/w)-L*(hi-lo))
        out[i]=tot
    return out

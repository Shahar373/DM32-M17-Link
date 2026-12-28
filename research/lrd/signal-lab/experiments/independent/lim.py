# SPDX-License-Identifier: MIT
import numpy as np, scipy.special as sp, json
from lib import *
f=np.linspace(-6000,6000,24001); S=step(f,3750,300)**2; S/=np.trapezoid(S,f)
t=np.arange(0,.05,2e-5); r=np.array([np.trapezoid(S*np.cos(TP*f*x),f) for x in t])
Ro=np.pi/4*r*sp.hyp2f1(.5,.5,2,np.minimum(r*r,1)); o={}
for f0 in (0,100,700,800):
    dens=2*np.trapezoid(Ro*np.cos(TP*f0*t),t); o[f0]=float(10*np.log10(dens/(np.pi/4*np.interp(f0,f,S))))
print('predicted small-signal limiter loss dB (same formula, per tone freq):',o); json.dump(o,open('lim.json','w'))

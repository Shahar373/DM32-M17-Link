# SPDX-License-Identifier: MIT
from lib import *
import json,time
rng=np.random.default_rng(1); R={}
# noise power through channel filter; noise only
m=make(rng,22,2000,sig=0); N0=10**-2.2
f=np.linspace(-24000,24000,480001); enb=np.trapezoid(step(f,3750,300)**2,f)
R['noise_power_ratio']=np.mean(abs(m['x'])**2)/(N0*enb); R['enb']=enb
R['raw_noise_ratio']=np.var(m['r'])/(N0*48000)
# high-CNR discriminator noise: var in +-W after ideal LPF = N0/(C) W^3/3
m=make(rng,60,2000,data=np.full(2000,1)); fd=m['fd']-np.mean(m['fd'])
P=abs(sf.rfft(fd))**2/len(fd)**2*2; ff=sf.rfftfreq(len(fd),1/48000)
R['fm_noise_ratio_3k']=P[(ff>10)&(ff<3000)].sum()/(1e-6*3000**3/3)
# Rice mean-frequency suppression: E f = f0(1-exp(-rho)), tone at const offset
for cn in (30,38,42):
    m=make(rng,cn,4000,f0=733.333333,data=np.full(4000,1)); rho=10**(cn/10)/enb
    R[f'mean_f_{cn}']=[m['fd'].mean(),700*(1-np.exp(-rho)),m['fd'].std()/np.sqrt(4000*30)]
# noise only: rate of +-2pi turns (Rice: B/(2 sqrt3) each sign crossing of negative real axis = r/2... )
for fs in (48000,96000,192000):
    m=make(rng,22,1000,sig=0,fs=fs); x=m['x']; im=x.imag; c=(im[1:]*im[:-1]<0)&((x.real[1:]+x.real[:-1])<0)
    b2=np.sqrt(np.trapezoid(step(f,3750,300)**2*f*f,f)/enb)
    R[f'axis_cross_{fs}']=[c.sum()/30, b2]   # Rice: zero crossings of Im = 2*b2, half with Re<0 -> b2 per s
    R[f'clip_noise_{fs}']=[float(np.mean(abs(m['c'])>32767)),float(m['c'].std()/K)]
    r=m['fd']; Q=abs(sf.rfft(r))**2/len(r)/fs; g=sf.rfftfreq(len(r),1/fs)
    R[f'Sf_low_{fs}']=float(Q[(g>1)&(g<300)].mean())
for k,v in R.items(): print(k,v)
json.dump(R,open('checks.json','w'),default=float)

# SPDX-License-Identifier: MIT
from lib import *
import sys,json,time
def recv(m,tal,f0):
    d=m['d']; fs=m['fs']
    tal.add('a_r',ser(mf(m['r'],fs,f0),d)); 
    tal.add('a_filt',ser(mf(m['x'],fs,f0),d))
    tal.add('lim_ideal',ser(mf(m['x']/abs(m['x']),fs,f0),d))
    q=m['q']; v=q.reshape(-1,NSA).mean(1)/(K*aud(np.array([0.]))[0])
    tal.add('b_nom',near(v,d,TONES+f0))
    g=slice(0,None); cen=np.array([v[d==i].mean() for i in range(4)])   # genie class means
    tal.add('b_genie_lev',near(v,d,cen))
    cu=np.cumsum(q)/K/aud(np.array([0.]))[0]*TP/FA; cu=cu-.5*q/K*TP/FA
    tal.add('c_naive_noeq',ser(mf(np.exp(1j*cu),FA,f0),d))
    for fm in (3000,3300,3600,3800):
        p,f=equal(q,fm,U=4); z=np.exp(1j*p)
        tal.add(f'c_eq{fm}_U4',ser(mf(z,4*FA,f0),d))
        w=1/np.sqrt(1+(f/2165)**2)
        tal.add(f'd_w_eq{fm}_U4',ser(mf(z*w,4*FA,f0),d))
        if fm in(3300,3600):
            p,f=equal(q,fm,U=1); tal.add(f'c_eq{fm}_U1',ser(mf(np.exp(1j*p),FA,f0),d))
            tal.add(f'd_w_eq{fm}_U1',ser(mf(np.exp(1j*p)/np.sqrt(1+(f/2165)**2),FA,f0),d))
    pc,_=equal(m['c'],3600,U=4); tal.add('c_eq3600_U4_noclip',ser(mf(np.exp(1j*pc),4*FA,f0),d))
if __name__=='__main__':
    out=sys.argv[1]; blocks=int(sys.argv[2]); f0=float(sys.argv[3]); fs=int(sys.argv[4]); O={}
    for i,cn in enumerate(map(float,sys.argv[5].split(','))):
        rng=np.random.default_rng([7,int(cn*10),int(f0),fs]); tal=Tally(); t=time.time(); cl=0
        for b in range(blocks):
            m=make(rng,cn,1000,fs=fs,f0=f0); recv(m,tal,f0); cl+=np.mean(abs(m['c'])>32767)/blocks
        o=tal.out(cn); O[cn]=o
        print(f'== {cn} f0={f0} fs={fs} theory {theory(cn):.4f} clip {cl:.2e} {time.time()-t:.0f}s')
        for k,v in o.items(): print(f"  {k:22s} {v['ser']:.4f} +-{v['sd']:.4f} loss {v['loss']} +- {v['loss_sd']}")
        json.dump(O,open(out,'w'),default=float)

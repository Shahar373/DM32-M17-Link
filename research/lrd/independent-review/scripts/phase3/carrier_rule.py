"""Does the A7 rule of S1 and S2 (lrdlab/decide.py) pass a radio it should not? Slow high-pass with the carrier there 15 s before; folding detectors. usage: carrier_rule.py [tries]"""
import sys, json, tempfile, pathlib
from review3 import *
from concurrent.futures import ProcessPoolExecutor
from lrd import radio as R
from lrdlab import path as P, synth as Y, capture as C, analyse as A, decide as D
import pathsim as Q
def one(a):
    kind,par,cn0,hz,seed=a; sec=10; lead=15.; r=np.random.default_rng([seed,int(hz),int(cn0),len(kind),int(par*1000)%99991])
    if kind in("none","hp","afc"):
        n=int((sec+lead+1)*R.FS); z=P.noise(sec+lead+1,r,cn0)[:n]; z=z+np.exp(2j*np.pi*hz*np.arange(z.size)/R.FS)
        hw=dict(up=16,counts=Y.COUNTS); 
        if par: hw[{"hp":"hp_hz","afc":"afc_hz"}[kind]]=par
        x=P.receive(z,P.Hw(**hw),r)[int(lead*8000):][:sec*8000]
    else:                                                   # this review's own path and detectors
        n=(sec+2)*Q.FB; t=np.arange(n)/Q.FB; s=np.sqrt(Q.FB/10**(cn0/10)/2)
        z=np.exp(2j*np.pi*hz*t)+s*(r.standard_normal(n)+1j*r.standard_normal(n)); z=Q.signal.oaconvolve(z,Q.signal.firwin(161,4150,window=("kaiser",7),fs=Q.FB),"same")
        y=Q.audio(Q.det(z,kind,4 if kind!="wrap" else 1,par),4 if kind!="wrap" else 1); x=np.clip(np.round(y*Y.COUNTS),-32768,32767).astype(np.int16)[8000:][:sec*8000]
    with tempfile.TemporaryDirectory() as d:
        q=A.dm32(C.read(C.write(pathlib.Path(d)/"x",x,"x",[],gain_calibration=C.NOMINAL,center_frequency_hz=433500000)))
    c=q.get("carrier") or {}; f=D.judge([q]); return a,c.get("offset_hz"),c.get("deficit_db"),{k:f[k]["cls"][:6] for k in("clicks","phase","afc")}
if __name__=="__main__":
    sec=10; N=int(sys.argv[1]); cases=[(k,p,c,hz,s) for k,p in (("none",0),("hp",.1),("hp",.3),("hp",1.),("wrap",0),("sin",0),("tri",0),("floor",.1)) for c in(30,36,40,42) for hz in(0,500.) for s in range(N)]
    with ProcessPoolExecutor(2) as ex: o=list(ex.map(one,cases,chunksize=1))
    for key in dict.fromkeys(x[0][:4] for x in o):
        q=[x for x in o if x[0][:4]==key]; print(*key,"| line at",[None if x[1] is None else round(float(x[1])) for x in q],"deficit",[None if x[2] is None else round(float(x[2]),1) for x in q],"phase",[x[3]["phase"] for x in q],"afc",[x[3]["afc"] for x in q])
    save("carrier_rule",[dict(detector=x[0][0],corner_hz=x[0][1],cn0=x[0][2],offset_hz=x[0][3],line_hz=None if x[1] is None else round(float(x[1]),1),deficit_db=None if x[2] is None else round(float(x[2]),2),**x[3]) for x in o],seconds=10)

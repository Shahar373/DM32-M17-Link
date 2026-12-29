"""Every interval of S2's statistics.csv again, from the incomplete beta and gamma functions of mpmath, and its denominators counted again. usage: bounds3.py [results folder]"""
from review3 import *
import csv,pathlib
from mpmath import mp,mpf,quad,betainc,findroot,gammainc,log,exp   # own arithmetic, not scipy's tables
R=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else P3/"results"); rd=lambda n:list(csv.DictReader(open(R/f"{n}.csv",encoding="utf-8")))
def root(f,a,b):
    for _ in range(200):
        c=(a+b)/2
        if f(c)>0: b=c
        else: a=c
    return (a+b)/2
def cp(k,n):                                  # binomial by its own sum in logs
    F=lambda k,p: betainc(k+1,n-k,p,1,regularized=True)   # P(X<=k)
    up=root(lambda p:(mpf("0.025") if k else mpf("0.05"))-F(k,p),mpf(0),mpf(1)); lo=root(lambda p:(1-F(k-1,p))-mpf("0.025"),mpf(0),mpf(1)) if k else mpf(0); return lo,up
def po(k,t):
    F=lambda k,m: gammainc(k+1,m,regularized=True)
    up=root(lambda m:(mpf("0.025") if k else mpf("0.05"))-F(k,m),mpf(0),mpf(1000)); lo=root(lambda m:(1-F(k-1,m))-mpf("0.025"),mpf(0),mpf(1000)) if k else mpf(0); return lo/t,up/t
bad=0; rows=[]
for q in rd("statistics"):
    k,n=int(q["events"]),float(q["out_of"]); lo,hi=po(k,n) if q["unit"]=="hour" else cp(k,int(n))
    ok=abs(float(q["hi"])-hi)<=1e-3*float(hi)+1e-12 and abs(float(q["lo"])-lo)<=1e-3*float(lo)+1e-12; bad+=not ok; rows.append(dict(group=q['group'],what=q['what'],events=k,out_of=n,unit=q['unit'],lo=float(lo),hi=float(hi),agrees=bool(ok)))
    print("ok " if ok else "BAD",q["group"][:18],"|",q["what"][:52],k,q["out_of"],f"{float(lo):.3g}..{float(hi):.3g}")
f=rd("false"); print("hours",sum(float(q["hours"]) for q in f),"windows",sum(int(q["answer_windows"]) for q in f),"decoded",sum(int(q["decoded"]) for q in f))
t={n:rd("transactions_"+n) for n in ("text","short","pauses","strong","fading","fading_more","tight")}
print("exchanges",{n:sum(int(q["exchanges"]) for q in v) for n,v in t.items()},sum(int(q["exchanges"]) for v in t.values() for q in v))
print("tight alone",sum(int(q["exchanges"]) for q in t["tight"]),"upper",float(cp(0,sum(int(q["exchanges"]) for q in t["tight"]))[1]))
print("bad",bad)
for q in rd("statistics_words"): print({k:q[k] for k in list(q)[:9]})
tight=sum(int(q["exchanges"]) for q in t["tight"]); save("bounds",rows,"HOST arithmetic",hours=sum(float(q["hours"]) for q in f),windows=sum(int(q["answer_windows"]) for q in f),exchanges=sum(int(q["exchanges"]) for v in t.values() for q in v),k9_tight_exchanges=tight,k9_tight_upper=float(cp(0,tight)[1]),disagree=bad)

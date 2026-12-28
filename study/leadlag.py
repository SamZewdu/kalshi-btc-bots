"""Does Robinhood move before Kalshi, and does following it pay? Uses data/live.csv from record.py, plus Kalshi's exact trade times.
   uv run python leadlag.py follow    buy right after a Robinhood jump, using only prices as they arrived here (fast)
   uv run python leadlag.py timing    who moves first, by exact source times (downloads Kalshi's trades slowly, so the live bot isn't blocked)"""
import csv, sys, time, numpy as np, pandas as pd, requests, warnings
from common import D
warnings.filterwarnings("ignore")
API="https://api.elections.kalshi.com/trade-api/v2/markets"; RATE=1.3; rng=np.random.default_rng(0)
R=[r for r in csv.reader(open(D/"live.csv")) if len(r)>3 and r[2] not in("error","none")]
def quotes(n,col): x=[(float(r[col]),float(r[2])) for r in R if r[0]==n]; return pd.Series(dict(x)).sort_index()
k=pd.DataFrame([(float(r[1]),r[2],float(r[4]),float(r[5]),float(r[6])) for r in R if r[0]=="kalshi"],columns=["t","tk","close","bid","ask"])
tks=k.groupby("tk").agg(lo=("t","min"),close=("close","first")).sort_values("close")
def get(url,p):
    while True:
        r=requests.get(url,params=p,timeout=20)
        if r.status_code==200: time.sleep(1/RATE); return r.json()
        time.sleep(3)
def boot(v,m,n=2000):
    """95% range, resampling whole markets."""
    g=pd.DataFrame(dict(v=v,m=m)).groupby("m").v.agg(["sum","count"]).values; i=rng.integers(0,len(g),(n,len(g))); s=g[i].sum(1); return np.quantile(s[:,0]/s[:,1],[.025,.975])

def follow():
    print(f"{(k.t.max()-k.t.min())/3600:.1f} hours, {k.tk.nunique()} markets, robinhood {len(quotes('robinhood',1))}, kalshi {len(k)}")
    won={}
    for tk in tks.index:
        m=get(f"{API}/{tk}",{})["market"]
        if m.get("result") in("yes","no"): won[tk]=float(m["result"]=="yes")
    g=np.arange(np.ceil(k.t.min()),k.t.max()); s=k.set_index("t"); rq=quotes("robinhood",1)
    ix=lambda q:np.clip(np.searchsorted(q.index.values,g,"right")-1,0,None)
    ki,ri=ix(s),ix(rq); fresh=(g-s.index.values[ki]<3)&(g-rq.index.values[ri]<3)      # drops the Mac's two naps and any missed reads
    bid,ask,tk,left=s.bid.values[ki],s.ask.values[ki],s.tk.values[ki],s.close.values[ki]-g; r=rq.values[ri]; F=lambda p:.07*p*(1-p)
    j=np.r_[np.full(3,np.nan),r[3:]-r[:-3]]; same=np.r_[np.zeros(3,bool),(tk[3:]==tk[:-3])&fresh[3:]&fresh[:-3]]
    ok=same&(left>75)&(bid>.05)&(ask<.95)
    for delay in(0,1):
        print(f"\nbuy {delay}s after a Robinhood jump over 3 seconds. Cents per contract, 95% range over whole markets")
        for J in(5,10,20,30,50):
            for h in(5,15,60,"end"):
                p,m,last=[],[],-1e9; gap=60 if h=="end" else h
                for i in np.flatnonzero(ok&(np.abs(np.nan_to_num(j))>=J)):
                    if g[i]-last<=gap: continue
                    a=i+delay
                    if a>=len(g) or not fresh[a] or tk[a]!=tk[i]: continue
                    up=j[i]>0; buy=ask[a] if up else 1-bid[a]
                    if h=="end":
                        if tk[i] not in won: continue
                        sell=won[tk[i]] if up else 1-won[tk[i]]; cost=F(buy)
                    else:
                        b=a+h
                        if b>=len(g) or not fresh[b] or tk[b]!=tk[i]: continue
                        sell=bid[b] if up else 1-ask[b]; cost=F(buy)+F(sell)
                    last=g[i]; p.append((sell-buy,sell-buy-cost)); m.append(tk[i])
                if len(p)>9:
                    q=100*np.array(p); lo,hi=boot(q[:,1],m); print(f"  ${J}+ jump, {'hold to end' if h=='end' else f'sell after {h}s':14s} n={len(q):5d}  before fees {q[:,0].mean():+.2f}  after fees {q[:,1].mean():+.2f} ({lo:+.1f} to {hi:+.1f})")

def trades(tk,lo,hi):
    f=D/f"trades_{tk}.parquet"
    if f.exists(): return pd.read_parquet(f)
    out,cur=[],None
    while True:
        j=get(f"{API}/trades",dict(ticker=tk,limit=1000,min_ts=int(lo),max_ts=int(hi),**({"cursor":cur} if cur else {})))
        out+=[(x["created_time"],float(x["yes_price_dollars"])) for x in j["trades"]]; cur=j.get("cursor")
        if not cur or not j["trades"]: break
    x=pd.DataFrame(out,columns=["t","p"]); x["t"]=pd.to_datetime(x.t,format="ISO8601").map(lambda v:v.timestamp()); x=x.sort_values("t",kind="stable").reset_index(drop=True); x.to_parquet(f)
    return x

def timing(n=24):
    """Take Robinhood's (or Coinbase's) change between two of its own quote times, and Kalshi's exact change over the same stretch shifted by a lag.
    Because Kalshi is read at the same instants, reading Robinhood only once a second doesn't make it look late."""
    pick=tks.index[1:-1][np.linspace(0,len(tks)-3,n).round().astype(int)]; lags=np.arange(-10,10.01,.25); S={"robinhood":[],"coinbase":[]}; used=[]; count=0
    src={a:quotes(a,3) for a in S}
    for c,tk in enumerate(pick):
        lo,cl=tks.loc[tk]; x=trades(tk,cl-900,cl); print(f"  {c+1}/{n} {tk} {len(x)} trades",flush=True); count+=len(x)
        if len(x)<200: continue
        tt,pp=x.t.values,x.p.values; at=lambda v:pp[np.clip(np.searchsorted(tt,v,"right")-1,0,None)]; used.append(tk)
        for a,q in src.items():
            q=q[(q.index>cl-870)&(q.index<cl-75)]; t0,t1=q.index.values[:-2],q.index.values[2:]; d=q.values[2:]-q.values[:-2]; mid=at(t0); m=(t1-t0<5)&(mid>.05)&(mid<.95)
            t0,t1,d=t0[m],t1[m],d[m]; row=[]
            for L in lags: y=at(t1+L)-at(t0+L); row.append((np.sum(d*y),np.sum(y*y)))
            S[a].append(np.r_[np.array(row).ravel(),np.sum(d*d)])
    print(f"{len(used)} markets, {count:,} Kalshi trades. A lag above 0 means Kalshi moved later")
    for a,v in S.items():
        v=np.array(v); f=lambda w:(w[...,0:-1:2]/np.sqrt(w[...,1:-1:2]*w[...,-1:])); c=f(v.sum(0)); b=f(v[rng.integers(0,len(v),(2000,len(v)))].sum(1)); best=lags[b.argmax(1)]
        print(f"{a}: match is strongest with Kalshi {lags[c.argmax()]:+.2f}s later, corr {c.max():.2f} (95% range {np.quantile(best,.025):+.2f} to {np.quantile(best,.975):+.2f}s)"); print("   ",{float(L):round(float(c[np.searchsorted(lags,L)]),2) for L in(-5,-3,-2,-1,-.5,0,.5,1,2,3,5,10)})
        per=[lags[f(w).argmax()] for w in v]; print("    by market:",sorted(float(p) for p in per))
{"follow":follow,"timing":timing}[sys.argv[1] if len(sys.argv)>1 else "follow"]()

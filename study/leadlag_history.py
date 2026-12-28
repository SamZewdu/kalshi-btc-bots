"""Who moves first, over recent hours, from exact trade times. Coinbase stands in for Robinhood, which publishes no second-by-second history.
   uv run python study/leadlag_history.py [markets]"""
import sys, time, numpy as np, pandas as pd, requests
from concurrent.futures import ThreadPoolExecutor
from common import D
N=int(sys.argv[1]) if len(sys.argv)>1 else 24
K="https://api.elections.kalshi.com/trade-api/v2/markets"
def get(u,**p):
    for i in range(8):
        r=requests.get(u,params=p,timeout=20)
        if r.status_code==200: return r
        time.sleep(1+i)
    r.raise_for_status()
T=lambda s:pd.to_datetime(s,format="ISO8601").map(lambda v:v.timestamp())
def kalshi(m):
    f=D/f"ktrades_{m['ticker']}.parquet"
    if f.exists(): return pd.read_parquet(f)
    out,cur=[],None
    while True:
        p=dict(ticker=m["ticker"],limit=1000)
        if cur: p["cursor"]=cur
        j=get(K+"/trades",**p).json(); out+=[(x["created_time"],float(x["yes_price_dollars"]),x["taker_side"]=="yes") for x in j["trades"]]; cur=j.get("cursor")
        if not cur or not j["trades"]: break
    x=pd.DataFrame(out,columns=["t","p","buy"]); x["t"]=T(x.t); x=x.sort_values("t",kind="stable"); x.to_parquet(f); return x
def coinbase(lo,hi):
    """Walk back from now to `lo`."""
    f=D/"cbtrades.parquet"; old=pd.read_parquet(f) if f.exists() else None
    out,after=[],None
    while True:
        p=dict(limit=1000); 
        if after: p["after"]=after
        r=get("https://api.exchange.coinbase.com/products/BTC-USD/trades",**p); j=r.json(); out+=[(x["time"],float(x["price"])) for x in j]; after=r.headers.get("cb-after")
        t=pd.Timestamp(j[-1]["time"]).timestamp()
        if t<lo or (old is not None and lo>=old.t.min() and t<old.t.max()): break
    x=pd.DataFrame(out,columns=["t","p"]); x["t"]=T(x.t); x=pd.concat([old,x]).drop_duplicates().sort_values("t",kind="stable"); x.to_parquet(f); return x
ms=get(K,series_ticker="KXBTC15M",status="settled",limit=N).json()["markets"]
for m in ms: m["cl"]=pd.Timestamp(m["close_time"]).timestamp()
t0=time.time()
with ThreadPoolExecutor(5) as ex: cbf=ex.submit(coinbase,min(m["cl"] for m in ms)-960,0); ks=list(ex.map(kalshi,ms)); cb=cbf.result()
print(f"{len(ms)} markets, {sum(map(len,ks))} Kalshi trades, {len(cb)} Coinbase trades, fetched in {time.time()-t0:.0f}s")
at=lambda t,p,g:p[np.clip(np.searchsorted(t,g,"right")-1,0,None)]
step=.25; w=int(2/step); X=[]
for m,k in zip(ms,ks):
    g=np.arange(m["cl"]-840,m["cl"]-60,step); kp=at(k.t.values,k.p.values,g); X.append((kp,at(cb.t.values,cb.p.values,g)))
def corr(l):
    a,b=[],[]
    for kp,cp in X:
        dc=cp[w:]-cp[:-w]; dk=kp[w:]-kp[:-w]; ok=(kp[w:]>.05)&(kp[w:]<.95); n=len(dc)
        i=np.arange(max(0,-l),n-max(0,l)); i=i[ok[i]]; 
        if len(i)>50 and dc[i].std()>0 and dk[i+l].std()>0: a.append(dc[i]/dc[i].std()); b.append(dk[i+l]/dk[i+l].std())
    return np.corrcoef(np.concatenate(a),np.concatenate(b))[0,1]
v={l*step:round(corr(l),3) for l in range(-20,21)}; print("Coinbase -> Kalshi, strongest at",max(v,key=v.get),"s ahead",{x:v[x] for x in (-3.,-2.,-1.,-.5,-.25,0.,.25,.5,1.,1.5,2.,3.,5.)})
F=lambda p:.07*p*(1-p); RNG=np.random.default_rng(0)
print("follow a Coinbase jump, filled at the next real trade on that side:")
for J in (10,20,30,50):
    for delay in (.25,1,2):
        for hold in (10,60,None):
            res=[]
            for m,k in zip(ms,ks):
                g=np.arange(m["cl"]-840,m["cl"]-75,step); c=at(cb.t.values,cb.p.values,g); s=int(3/step); j=np.r_[np.zeros(s),c[s:]-c[:-s]]
                by,sy=k[k.buy],k[~k.buy]; bt,bp,st,sp=by.t.values,by.p.values,sy.t.values,sy.p.values; last=0
                for i in np.nonzero(np.abs(j)>=J)[0]:
                    t=g[i]
                    if t-last<max(hold or 60,15): continue
                    up=j[i]>0; et,ep=(bt,bp) if up else (st,sp); a=np.searchsorted(et,t+delay)
                    if a>=len(et) or et[a]-t>delay+3 or not .05<ep[a]<.95: continue
                    buy=ep[a] if up else 1-ep[a]; last=t
                    if hold is None: val=float((m["result"]=="yes")==up); f=F(buy)
                    else:
                        xt,xp=(st,sp) if up else (bt,bp); b=np.searchsorted(xt,et[a]+hold)
                        if b>=len(xt): continue
                        val=xp[b] if up else 1-xp[b]; f=F(buy)+F(val)
                    res.append((m["ticker"],val-buy,val-buy-f))
            if len(res)>=10:
                r=pd.DataFrame(res,columns=["tk","g","n"]); q=r.groupby("tk").n.agg(["sum","count"]).values; b=q[RNG.integers(0,len(q),(1000,len(q)))].sum(1); lo,hi=np.percentile(b[:,0]/b[:,1],[2.5,97.5])
                print(f"  ${J}+ jump, filled {delay:>4}s later, {'hold to end' if hold is None else f'sell after {hold}s':14} n={len(r):4d} before fees {100*r.g.mean():+6.2f}c after {100*r.n.mean():+6.2f}c ({100*lo:+.1f} to {100*hi:+.1f})")

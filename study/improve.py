"""Can the entry decision be made better? Picks every setting on the older half of data/long, then scores it once on the newer half."""
import sys, numpy as np, pandas as pd
from common import D, fee, boot
L = D/"long"
def load():
    m = pd.read_parquet(L/"markets.parquet"); m = m[m.result.isin(["yes","no"])]
    q = pd.read_parquet(L/"quotes.parquet"); c = pd.read_parquet(L/"coinbase.parquet").set_index("ts").coinbase
    full = c.reindex(range(int(c.index.min()), int(c.index.max())+60, 60)); lr = np.log(full.ffill(limit=2)).diff()
    vol = lr.rolling(60, min_periods=30).std()
    d = q.merge(m[["ticker","close_ts","floor_strike","result"]], on="ticker").dropna(subset=["floor_strike"])
    d["left"] = ((d.close_ts - d.ts)/60).round().astype(int); d = d[d.left.between(1,14)].sort_values(["ticker","ts"])
    g = d.groupby("ticker")
    for k in ("tr_low","tr_high","bid","ask"): d[k+"_n"] = g[k].shift(-1)
    d["mid"] = (d.bid + d.ask)/2; d["mid_prev"] = g.mid.shift(1)
    d["px"] = d.ts.map(full); d["vol"] = d.ts.map(vol)*d.px; d["r1"] = d.ts.map(lr)*d.px; d["r5"] = d.ts.map(lr.rolling(5).sum())*d.px
    d = d.dropna(subset=["px","vol","r5"]); d = d[(d.bid > 0) & (d.ask < 1) & (d.ask > d.bid)].copy()
    d["delta"] = d.px - d.floor_strike; d["gap"] = d.delta.abs(); d["up"] = d.delta > 0; d["yes"] = d.result == "yes"
    d["win"] = d.up == d.yes; d["cost"] = np.where(d.up, d.ask, 1-d.bid); d["mult"] = 1/d.cost
    d["z"] = d.delta/(d.vol*np.sqrt(d.left)); d["spread"] = d.ask - d.bid
    t = pd.to_datetime(d.close_ts, unit="s"); d["day"] = t.dt.date.astype(str); d["hour"] = t.dt.hour; d["dow"] = t.dt.day_of_week
    d["pnl"] = d.win - d.cost - fee(d.cost); return d
def first(x): return x.sort_values("ts").drop_duplicates("ticker")
def stat(x):
    if len(x) < 10: return dict(n=len(x))
    lo, hi = boot(x); return dict(n=len(x), per_day=round(len(x)/x.day.nunique(),1), won=round(100*x.win.mean(),1), c=round(100*x.pnl.mean(),2), lo=round(100*lo,2), hi=round(100*hi,2),
        usd10=round((10/x.cost*x.pnl).sum(),0))
def sam(d, g1, g2):
    main = d.left.between(8,11) & (d.mult > 1.2) & (d.gap >= g1); late = d.left.between(1,5) & (d.mult <= 1.2) & (d.gap >= g2) & (d.spread <= .0301)
    return first(d[(main & (d.spread <= .0301)) | late])
def maker(x, strict):
    """Rest a limit order at the best price on our side for the next minute. No maker fee on this series."""
    s = x.side_up; p = np.where(s, x.bid, 1-x.ask)
    hit = np.where(s, (x.tr_low_n < x.bid-1e-9) if strict else (x.tr_low_n <= x.bid+1e-9), (x.tr_high_n > x.ask+1e-9) if strict else (x.tr_high_n >= x.ask-1e-9))
    y = x.copy(); y["cost"] = p; y["win"] = s == x.yes; y["pnl"] = y.win - p; return y[hit]
def feats(d):
    p = d.mid.clip(.004,.996); L_ = np.log(p/(1-p)); pp = d.mid_prev.fillna(d.mid).clip(.004,.996); z = d.z.clip(-6,6); s = d.vol
    dl = L_ - np.log(pp/(1-pp)); t = d.left/10
    return np.c_[np.ones(len(d)), L_, L_*t, L_*np.abs(L_)/5, z, z*t, (d.r1/s).clip(-6,6), (d.r5/s/2.2).clip(-6,6), dl.clip(-3,3)]
def fit(X, y, ridge=5.0):
    w = np.zeros(X.shape[1])
    for _ in range(30):
        p = 1/(1+np.exp(-X@w)); H = X.T@(X*(p*(1-p))[:,None]) + ridge*np.eye(len(w)); w = w + np.linalg.solve(H, X.T@(y-p) - ridge*w*0)
    return w
def value(d, w, margin, lo=1, hi=14):
    """Buy whichever side the model says is underpriced by more than `margin` after the fee."""
    p = 1/(1+np.exp(-feats(d)@w)); eu = p - d.ask - fee(d.ask); ed = (1-p) - (1-d.bid) - fee(d.bid)
    x = d.copy(); x["edge"] = np.maximum(eu, ed); x["side_up"] = eu >= ed; x["win"] = x.side_up == x.yes; x["cost"] = np.where(x.side_up, x.ask, 1-x.bid)
    x["pnl"] = x.win - x.cost - fee(x.cost); return first(x[(x.edge > margin) & x.left.between(lo,hi)])
if __name__ == "__main__":
    pd.set_option("display.width",220); pd.set_option("display.max_rows",400); pd.set_option("display.max_columns",30)
    d = load(); days = sorted(d.day.unique()); cut = days[len(days)//2]; A, B = d[d.day < cut], d[d.day >= cut]
    print(f"{d.ticker.nunique()} markets, {days[0]} to {days[-1]}; A = before {cut}, B = after. BTC {d.px.min():.0f}-{d.px.max():.0f}, median hourly-vol $/sqrt(min): A {A.vol.median():.0f} B {B.vol.median():.0f}")
    print("\n# 1. dollar-gap rules, all six months, then each half")
    print(pd.DataFrame([dict(rule=f"{a}/{b}", part=n, **stat(sam(x,a,b))) for a,b in ((90,90),(150,300),(300,300)) for n,x in (("all",d),("A",A),("B",B))]).to_string())
    print(pd.DataFrame([dict(rule=k, part=n, **stat(sam(x,a,b))) for k,a,b in (("main only 150",150,9e9),("late only 300",9e9,300),("late only 200",9e9,200)) for n,x in (("all",d),("A",A),("B",B))]).to_string())
    print("\n# 2. gap measured in 'normal moves' (z) instead of dollars; pick best on A, score on B")
    for nm, lo, hi, cond in (("main",8,11,lambda x:x.mult>1.2),("late",1,5,lambda x:x.mult<=1.2)):
        R=[]
        for col in ("gap","z"):
            for th in ((50,75,100,150,200,250,300,400) if col=="gap" else (.5,.75,1,1.25,1.5,2,2.5,3,4)):
                f=lambda x:first(x[x.left.between(lo,hi)&cond(x)&(x[col].abs()>=th)]); a,b=stat(f(A)),stat(f(B)); R.append(dict(rule=nm,by=col,th=th,**{"A_"+k:a.get(k) for k in("n","c","lo","hi")},**{"B_"+k:b.get(k) for k in("n","c","lo","hi")}))
        print(pd.DataFrame(R).to_string())
    print("\n# 3. value rule: model fitted on A only (A columns are flattered), scored on B")
    w = fit(feats(A), A.yes.values.astype(float)); print("weights", w.round(3))
    R=[]
    for lo,hi in ((1,14),(8,11),(1,5),(6,14)):
        for mg in (0,.005,.01,.02,.03,.05): R.append(dict(window=f"{lo}-{hi}",margin=mg,**{"A_"+k:v for k,v in stat(value(A,w,mg,lo,hi)).items() if k in("n","c","lo")},**{"B_"+k:v for k,v in stat(value(B,w,mg,lo,hi)).items()}))
    print(pd.DataFrame(R).to_string())
    print("\n# 4. same signals, but waiting with a limit order (no fee). strict = price must trade through us, touch = any trade at our price fills us")
    R=[]
    for nm,sel in (("fav 8-11 >1.2x", lambda x:first(x[x.left.between(8,11)&(x.mult>1.2)&(x.gap>=50)])),("main 150",lambda x:first(x[x.left.between(8,11)&(x.mult>1.2)&(x.gap>=150)])),("late 300",lambda x:first(x[x.left.between(2,5)&(x.mult<=1.2)&(x.gap>=300)])),
                   ("late 100",lambda x:first(x[x.left.between(2,5)&(x.mult<=1.2)&(x.gap>=100)])),("any side w/ gap, min 13",lambda x:first(x[x.left==13]))):
        for n,x in (("A",A),("B",B)):
            s=sel(x).assign(side_up=lambda y:y.up)
            R.append(dict(rule=nm,part=n,taker_n=len(s),taker_c=round(100*s.pnl.mean(),2),**{"strict_"+k:v for k,v in stat(maker(s,True)).items() if k in("n","c","lo","hi")},**{"touch_"+k:v for k,v in stat(maker(s,False)).items() if k in("n","c","lo","hi")}))
    for mg in (-.01,0,.01):
        for n,x in (("A",A),("B",B)):
            s=value(x,w,mg); s=s[s.left>=2]; R.append(dict(rule=f"value {mg}",part=n,taker_n=len(s),taker_c=round(100*s.pnl.mean(),2),**{"strict_"+k:v for k,v in stat(maker(s,True)).items() if k in("n","c","lo","hi")},**{"touch_"+k:v for k,v in stat(maker(s,False)).items() if k in("n","c","lo","hi")}))
    print(pd.DataFrame(R).to_string())
    print("\n# 5. is Kalshi's price fair? win rate minus price, by price, all minutes, cents before fee")
    e=d.assign(b=pd.cut(np.maximum(d.mid,1-d.mid),[.5,.6,.7,.8,.9,.95,.98,1]),fw=np.where(d.mid>=.5,d.yes,~d.yes)-np.maximum(d.mid,1-d.mid),tl=pd.cut(d.left,[0,2,5,8,11,14]))
    for n,x in (("A",e[e.day<cut]),("B",e[e.day>=cut])): print(n); print((100*x.pivot_table(index="b",columns="tl",values="fw",observed=True)).round(2).to_string())
    print("\n# 6. spread cap / hour / weekday on the 8-11 min >1.2x $50 rule: profit in A vs B, cents")
    s=first(d[d.left.between(8,11)&(d.mult>1.2)&(d.gap>=50)]); s=s.assign(h=s.hour//4*4,half=np.where(s.day<cut,"A","B"))
    for k in ("h","dow"): print((100*s.pivot_table(index=k,columns="half",values="pnl")).round(1).T.to_string())

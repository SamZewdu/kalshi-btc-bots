"""Search for entry rules. Stage 1: 30 Jun to 4 Nov (half the markets). Stage 2: 5 Nov to 27 Dec. The other half of the older markets is never read here.
Every rule = one minute, one side, and up to three conditions. Also runs the same search on fake outcomes where Kalshi's price is exactly fair, to see how many 'winners' luck makes."""
import sys, numpy as np, pandas as pd, itertools, json
import improve; from common import D, fee
L = D/"long"
def table():
    improve.L = L/"search"
    for f in ("markets","coinbase"):
        if not (L/"search"/f"{f}.parquet").exists(): (L/"search"/f"{f}.parquet").symlink_to(L/f"{f}.parquet")
    d = improve.load(); m = pd.read_parquet(L/"markets.parquet").sort_values("close_ts").reset_index(drop=True)
    m["yes"] = (m.result == "yes").astype(float); m["mv"] = pd.to_numeric(m.expiration_value, errors="coerce") - m.floor_strike
    ok = m.close_ts.diff().eq(900)                                     # known at the open: how earlier markets ended
    m["p1"] = m.yes.shift(1).where(ok); m["p2"] = m.yes.shift(2).where(ok & ok.shift(1)); m["p3"] = m.yes.shift(3).where(ok & ok.shift(1) & ok.shift(2)); m["pmv"] = m.mv.shift(1).where(ok)
    d = d.merge(m[["ticker","p1","p2","p3","pmv"]], on="ticker", how="left").sort_values(["ticker","ts"])
    g = d.groupby("ticker"); d["mid3"] = g.mid.shift(3); d["bid3"] = g.bid.shift(-3); d["ask3"] = g.ask.shift(-3)
    c = pd.read_parquet(L/"coinbase.parquet").set_index("ts").coinbase; full = c.reindex(range(int(c.index.min()), int(c.index.max())+60, 60)).ffill(limit=2); lr = np.log(full).diff()
    d["r15"] = d.ts.map(lr.rolling(15).sum())*d.px; d["r60"] = d.ts.map(lr.rolling(60).sum())*d.px
    d["v10"] = d.ts.map(lr.rolling(10).std())*d.px; d["vday"] = d.ts.map(lr.rolling(1440, min_periods=600).std())*d.px
    t = pd.to_datetime(d.close_ts-900, unit="s", utc=True).dt.tz_convert("America/Denver"); d["h"] = t.dt.hour; d["wd"] = t.dt.day_of_week; d["q"] = t.dt.minute//15
    return d
def conditions(x, s):
    """Yes/no facts about each market at this minute, from the point of view of the side being bought (s = +1 up, -1 down)."""
    c = np.where(s > 0, x.ask, 1-x.bid); z = s*x.z; v = x.vol; C = {}
    def cuts(n, a, qs, names=None):
        for q in qs: C[f"{n} >= {q:g}"] = a >= q; C[f"{n} < {q:g}"] = a < q
    cuts("price", c, (.1,.2,.3,.4,.5,.6,.7,.8,.9,.95)); cuts("gap in normal moves", z, (-2,-1,-.5,0,.5,1,1.5,2,3)); cuts("gap $", s*x.delta, (-200,-100,-50,50,100,200,300))
    cuts("last minute's BTC move", s*x.r1/v, (-1,0,1)); cuts("5-minute BTC move", s*x.r5/v/5**.5, (-1,0,1)); cuts("15-minute BTC move", s*x.r15/v/15**.5, (-1,0,1)); cuts("hour's BTC move", s*x.r60/v/60**.5, (-1,0,1))
    cuts("Kalshi price change, 1 min", s*(x.mid-x.mid_prev), (-.05,0,.05)); cuts("Kalshi price change, 3 min", s*(x.mid-x.mid3), (-.1,0,.1))
    cuts("last 10 min vs hour volatility", x.v10/v, (.7,1,1.4)); cuts("hour vs day volatility", v/x.vday, (.6,1,1.5)); cuts("spread", x.spread, (.015,)); 
    for k in range(0,24,4): C[f"starts {k}-{k+4}h Denver"] = x.h.between(k,k+3)
    C["weekend"] = x.wd >= 5; C["weekday"] = x.wd < 5
    for k in range(4): C[f"starts at :{15*k:02d}"] = x.q == k
    w = lambda p: p if s > 0 else 1-p
    C["last market went our way"] = w(x.p1) == 1; C["last market went against us"] = w(x.p1) == 0
    C["last 3 went our way"] = (w(x.p1) == 1)&(w(x.p2) == 1)&(w(x.p3) == 1); C["last 3 went against us"] = (w(x.p1) == 0)&(w(x.p2) == 0)&(w(x.p3) == 0)
    return list(C), np.column_stack([np.asarray(v, dtype=bool) for v in C.values()]).astype(np.float32), c
BANDS = [("any price",0,1),("price under 0.35",0,.35),("price 0.35 to 0.65",.35,.65),("price 0.65 to 0.83",.65,.83),("price 0.83 to 0.95",.83,.95),("price above 0.95",.95,1)]
def sums(C, p, v):
    """count, total profit and total variance (what the prices imply) for every pair of conditions at once"""
    return C.T@C, C.T@(C*p[:,None]), C.T@(C*v[:,None])
def tstat(n, a, b):
    with np.errstate(all="ignore"): return a/n, a/np.sqrt(b)      # a run of small wins with no loss yet does not count as certainty
def scan(d, cut, rng=None, keep=True, minn=(150,100), t1=3.0, t2=1.65):
    out, N = [], {"hold":[0,0,0], "sell after 3 min":[0,0,0]}; U = None if rng is None else pd.Series(rng.random(d.ticker.nunique()), index=d.ticker.unique())      # one draw per market, shared by all its minutes
    for left in range(1,15):
        x = d[d.left == left]; a = (x.day < cut).values
        y = x.yes.values.astype(float) if rng is None else (x.ticker.map(U).values < x.mid.values).astype(float)
        for s in (1,-1):
            names, C, c = PRE[left, s] if (left, s) in PRE else PRE.setdefault((left, s), conditions(x, s)); K = len(names); iu = np.triu_indices(K)
            for ex in ("hold","sell after 3 min"):
                if ex == "hold": p = (y if s > 0 else 1-y) - c - fee(c); v = c*(1-c)
                elif rng is not None or left < 5: continue
                else: e = np.where(s > 0, x.bid3, 1-x.ask3); p = e - fee(e) - c - fee(c); p = np.where(np.isfinite(p), p, 0); b = pd.Series(np.floor(c*20)); v = pd.Series(p**2).groupby(b).transform("mean").values
                for bn, lo, hi in BANDS:
                    k = (c > lo)&(c <= hi)&(c > 0)&(c < 1); A, B = k&a, k&~a
                    n1,m1,q1 = sums(C[A], p[A].astype(np.float32), v[A].astype(np.float32)); av, t = tstat(n1,m1,q1); good = np.zeros((K,K),bool); good[iu] = True; good &= n1 >= minn[0]; N[ex][0] += int(good.sum()); w = good&(t > t1); N[ex][1] += int(w.sum())
                    if not w.any(): continue
                    n2,m2,q2 = sums(C[B], p[B].astype(np.float32), v[B].astype(np.float32)); av2, tt2 = tstat(n2,m2,q2); z = w&(n2 >= minn[1])&(tt2 > t2); N[ex][2] += int(z.sum())
                    if keep:
                        for i,j in zip(*np.where(z)): out.append((left,"up" if s>0 else "down",ex,bn,names[i],names[j] if i != j else "",int(n1[i,j]),100*av[i,j],t[i,j],int(n2[i,j]),100*av2[i,j],tt2[i,j]))
    return N, pd.DataFrame(out, columns=["left","side","exit","band","A","B","n1","c1","t1","n2","c2","t2"])
PRE = {}
if __name__ == "__main__":
    import time; t0 = time.time(); cut = "2026-11-05"; cache = L/"search"/"table.parquet"; pd.set_option("display.width",250); pd.set_option("display.max_columns",30); pd.set_option("display.max_colwidth",45)
    if len(sys.argv) > 1:                                      # python search.py <seeds>: luck runs
        d = pd.read_parquet(cache)
        for i in map(int, sys.argv[1:]): N, _ = scan(d, cut, np.random.default_rng(i), keep=False); print("fair-price luck run", i, N["hold"], f"[{time.time()-t0:.0f}s]")
    else:
        d = table(); d.to_parquet(cache); a = d[d.day < cut]; print(a.ticker.nunique(), "+", d.ticker.nunique()-a.ticker.nunique(), "markets", d.day.min(), d.day.max(), f"{time.time()-t0:.0f}s")
        N, R = scan(d, cut); print("[rules tried, passed stage 1 (t>3), also passed stage 2 (t>1.65)]", N, f"[{time.time()-t0:.0f}s]"); R.to_parquet(D/"search.parquet")
        R["score"] = np.minimum(R.t1, R.t2)
        for ex, g in R.groupby("exit"): print("\n", ex, len(g)); u = g.sort_values("score", ascending=False).drop_duplicates(["left","side","n1","c1"]); print(len(u), "distinct; by minutes left:", u.left.value_counts().sort_index().to_dict(), "by band:", u.band.value_counts().to_dict()); print(u.head(32).round(2).drop(columns="exit").to_string())

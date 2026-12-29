"""Would the midpoint idea have worked? Fixed before looking.
At the end of each minute, 14 to 2 minutes left, rest a pretend bid on Up and on Down, some cents under the midpoint. Leave each up for one minute, then cancel.
No fee on waiting orders. Hold to the end. Two fill assumptions bracket the truth: "past" = price had to trade beyond the bid, "touch" = any trade at the bid counts.
Usage: python midpoint_test.py FOLDER [FOLDER...], each holding quotes.parquet and markets.parquet"""
import sys, numpy as np, pandas as pd
R = np.random.default_rng(0)
def load(f):
    m = pd.read_parquet(f+"/markets.parquet"); q = pd.read_parquet(f+"/quotes.parquet").sort_values(["ticker","ts"])
    m = m[m.result.isin(["yes","no"])]; q = q.merge(m[["ticker","close_ts","result"]], on="ticker")
    q["left"] = (q.close_ts-q.ts)/60; g = q.groupby("ticker")
    for c in ("ts","tr_low","tr_high","bid","ask"): q["n_"+c] = g[c].shift(-1)
    return q[(q.n_ts-q.ts == 60) & q.left.between(2,14)].assign(src=f)
q = pd.concat([load(f) for f in sys.argv[1:]], ignore_index=True)
q = q[(q.bid > 0) & (q.ask < 1) & (q.ask > q.bid)]; q["mid"] = (q.bid+q.ask)/2; q["yes"] = (q.result == "yes").astype(float); q["day"] = pd.to_datetime(q.close_ts, unit="s").dt.date
q["n_mid"] = (q.n_bid+q.n_ask)/2; w = q[q.mid.between(.10,.90) & (q.ask-q.bid <= .0301)].copy()
print(f"{w.ticker.nunique()} markets, {len(w)} looks, {w.day.min()} to {w.day.max()}; average spread {100*(w.ask-w.bid).mean():.2f}c")
def ci(v, d):
    g = pd.DataFrame(dict(v=np.asarray(v), d=np.asarray(d))).groupby("d").v.agg(["sum","count"]).values; s = g[R.integers(0,len(g),(2000,len(g)))].sum(1); return np.percentile(100*s[:,0]/s[:,1],[2.5,97.5])
print("\nIs the midpoint a fair value? midpoint band, looks, average midpoint, how often Up won")
for (a,b),g in ((k,w[w.mid.between(*k,inclusive='left')]) for k in [(i/10,(i+1)/10) for i in range(1,9)]): print(f"  {a:.1f}-{b:.1f} {len(g):7} {100*g.mid.mean():5.1f}% {100*g.yes.mean():5.1f}%")
fee = lambda p: .07*p*(1-p)
for s,c,y in (("Up",w.ask,w.yes),("Down",1-w.bid,1-w.yes)): v = y-c-fee(c); print(f"buy {s} at once, every look: {100*v.mean():+.2f}c  (price over midpoint {100*(c-(w.mid if s=='Up' else 1-w.mid)).mean():.2f}c, fee {100*fee(c).mean():.2f}c)")
def bids(e):
    T = 1e-9
    if e is None: u, d = w.bid, 1-w.ask                                            # join the best price on each side
    else: u, d = np.floor((w.mid-e)*100+T)/100, np.floor((1-w.mid-e)*100+T)/100    # whole cents, never crossing
    return u, d
print("\nrest a bid on both sides for a minute, hold what fills")
for e in (None,.01,.02,.03,.05):
    u, d = bids(e)
    for how in ("past","touch"):
        k = 1e-9 if how == "touch" else -1e-9
        fu = (w.n_tr_low <= u+k); fd = (w.n_tr_high >= 1-d-k)
        V = np.r_[(w.yes-u)[fu], (1-w.yes-d)[fd]]; D = np.r_[w.day[fu], w.day[fd]]; M = np.r_[(w.n_mid-u)[fu], (1-w.n_mid-d)[fd]]; both = fu & fd
        lo, hi = ci(V, D); one = np.r_[(w.yes-u)[fu&~fd], (1-w.yes-d)[fd&~fu]]
        src = " ".join(f"{s.split('/')[-1]} {100*np.r_[(w.yes-u)[fu&(w.src==s)],(1-w.yes-d)[fd&(w.src==s)]].mean():+.2f}" for s in w.src.unique())
        print(f"{'join best bid' if e is None else f'{100*e:.0f}c under midpoint':20} {how:5} filled {100*(fu.mean()+fd.mean())/2:4.0f}% n={len(V):6} per contract {100*np.nanmean(V):+.2f}c ({lo:+.2f} to {hi:+.2f}) | worth a minute later vs paid {100*np.nanmean(M):+.2f}c | both filled {100*both.mean():.0f}% of looks, only one side: {100*one.mean():+.2f}c | {src}")

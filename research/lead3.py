"""Is the Solo filter real? Compare with the same filter without the trees, and with trees from other weeks. Run after research/lead2.py, the same way."""
import os, sys; sys.path[:0] = [".", "study", "research"]
import wider as w, numpy as np, pandas as pd; from judge import bets, solo, likely; from common import fee; from signals import S; import lead as L
os.nice(15); d = w.kalshi_rows(); t = d[d.month >= w.MONTHS[0]].reset_index(drop=True); days = t.day.nunique(); U = pd.read_parquet(L.FULL).v; near = lambda k: np.nan_to_num(U.reindex(pd.MultiIndex.from_arrays([d.close_ts.astype(int)-k*86400, d.left])).values); wrong = [k for k in range(3, 108, 5)]
X2 = {"trees": near(0), **{f"w{k}": near(k) for k in wrong}}; X, at = w.lay(d, X2); s = solo(t); sb = bets(t, s); side = s[sb.index]; c = sb.cost.values
def split(p): pr = np.where(side > 0, p[sb.index], 1-p[sb.index]); return pr-c-fee(c) > 0
def diff(q, n=4000):
    g = pd.DataFrame(dict(d=sb.day.values, a=sb.cents.values*q, na=q*1., b=sb.cents.values*~q, nb=~q*1.)).groupby("d").sum().values; i = np.random.default_rng(0).integers(0, len(g), (n, len(g))); z = g[i].sum(1); return np.percentile(z[:, 0]/z[:, 1]-z[:, 2]/z[:, 3], [2.5, 97.5])
def tell(n, q): a, b = sb.cents[q].mean(), sb.cents[~q].mean(); lo, hi = diff(q); print(f"{n:24} keeps {q.sum()} at {a:+.2f}c, drops {(~q).sum()} at {b:+.2f}c, difference {a-b:+.2f} ({lo:+.1f} to {hi:+.1f})"); return a-b
q = split(w.walk(d, X, at, ["trees"])); tell("with the trees", q); tell("without the trees", split(w.walk(d, X, at, []))); ds = []
for k in wrong: r = split(w.walk(d, X, at, [f"w{k}"])); ds.append(sb.cents[r].mean()-sb.cents[~r].mean())
print("trees from other weeks, difference:", np.round(ds, 1), "average", round(np.mean(ds), 2))
print("by month, kept / dropped:", {m: (int(q[k].sum()), round(sb.cents[k & q].mean(), 1), int((~q[k]).sum()), round(sb.cents[k & ~q].mean(), 1)) for m in w.MONTHS if (k := (sb.month == m).values).any()})
L.show("kept, prices 1c worse", bets(t.assign(bid=t.bid-.01, ask=t.ask+.01), s)[lambda x: q if len(x) == len(q) else slice(None)], days)
print("bets a day:", round(q.sum()/days, 1), "| a day at $10: Solo", round(sb.usd.sum()/days, 2), "filtered", round(sb.usd[q].sum()/days, 2)); by = sb.usd.where(~q, 0).groupby(sb.day).sum().reindex(sorted(t.day.unique()), fill_value=0.); print("money saved a day by dropping the rest", round(-by.mean(), 2), -likely(by.index, by.values)[::-1].round(2))

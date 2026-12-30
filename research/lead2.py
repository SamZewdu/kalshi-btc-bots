"""Two last checks on the lead, decided before looking: teach the trees again each quarter on everything up to then, and use them to filter the Solo rule. Run after research/lead.py, the same way."""
import os, sys, time; sys.path[:0] = [".", "study", "research"]
import lead as L, wider as w, numpy as np, pandas as pd; from judge import bets, edge, solo, loss, likely; from common import fee; from signals import S
os.nice(15); t0 = time.time(); F2 = S/"push_quarterly.parquet"
if not F2.exists():
    from sklearn.ensemble import HistGradientBoostingClassifier as H
    d = w.made(tuple(range(14, 0, -1))).sort_index(); d[w.ALL] = d[w.ALL].astype("float32"); old = pd.read_parquet(L.FULL); parts = [old[old.index.get_level_values(0) < 1775001600]]      # up to 1 Apr 2026: the first version
    cuts = [int(pd.Timestamp(x, tz="UTC").timestamp()) for x in ("2026-04-01", "2026-07-01", "2026-10-01", "2027-01-01")]; X = lambda d, q: np.column_stack([q.astype("float32"), d.left.values.astype("float32"), d.zz.values.astype("float32"), d[w.ALL].values])
    for a, z in zip(cuts, cuts[1:]):
        tr, te = d[d.end < a-900], d[(d.end >= a) & (d.end < z)]; b = w.fit(w.begin(tr), tr.y.values, 0., 10.); q0 = b(w.begin(te), 0.); m = H(learning_rate=.03, max_iter=150, max_leaf_nodes=16, min_samples_leaf=3000, l2_regularization=100, random_state=0).fit(X(tr, b(w.begin(tr), 0.)), tr.y.values)
        q = np.clip(m.predict_proba(X(te, q0))[:, 1], .002, .998); parts.append(pd.DataFrame(dict(v=np.log(q/(1-q))-q0), index=pd.MultiIndex.from_arrays([te.end, te.left], names=old.index.names))); print(f"taught up to {pd.to_datetime(a, unit='s').date()} {time.time()-t0:.0f}s", flush=True); del tr, te
    pd.concat(parts).to_parquet(F2); del d
d = w.kalshi_rows(); t = d[d.month >= w.MONTHS[0]].reset_index(drop=True); days = t.day.nunique(); y = t.y.values; ix = pd.MultiIndex.from_arrays([d.close_ts.astype(int), d.left]); X2 = {n: np.nan_to_num(pd.read_parquet(f).v.reindex(ix).values) for n, f in (("taught once", L.FULL), ("each quarter", F2))}; X, at = w.lay(d, X2); P = {k: w.walk(d, X, at, [k]) for k in X2}; b0 = w.walk(d, X, at, [])
for k, p in P.items():
    g = 1e4*(loss(b0, y)-loss(p, y)); print(k, "gain", round(g.mean(), 2), likely(t.day, g).round(1)); [L.show(f"{k}, {100*e:.0f}c edge", bets(t, L.pick(t, p, e)), days) for e in (.02, .03, .04)]
m = bets(t, L.pick(t, P["each quarter"], .03)); print(" each quarter, 3c, by month", {a: (len(b), round(b.cents.mean(), 1)) for a, b in m.groupby("month")})
s = solo(t); sb = bets(t, s); L.show("Solo rule, all", sb, days)
for k, p in P.items():
    c = np.where(sb.index.map(lambda i: s[i] > 0), t.ask[sb.index], 1-t.bid[sb.index]); pr = np.where(s[sb.index] > 0, p[sb.index], 1-p[sb.index]); e = pr-c-fee(c); [L.show(f"Solo bets where {k} sees {n}", sb[q], days) for n, q in (("a profit", e > 0), ("no profit", e <= 0))]
print(f"{time.time()-t0:.0f}s")

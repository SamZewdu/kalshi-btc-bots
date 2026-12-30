"""Try to break the wider search's one lead: trees taught on Bitcoin in 2024 and 2025 only, then blended with Kalshi's price month by month.
  uv run --no-sync --offline --with scikit-learn python research/lead.py      (needs research/wider.py btc to have run)"""
import os, sys, time; sys.path[:0] = [".", "study", "research"]
import wider as w, numpy as np, pandas as pd; from judge import bets, likely, edge, loss, solo; from common import fee
from signals import S
FULL = S/"push_all.parquet"
def teach():
    """The same trees, for every minute from 14 to 1. Settings are the ones used in the search, not tuned."""
    from sklearn.ensemble import HistGradientBoostingClassifier as H
    d = w.made(tuple(range(14, 0, -1))).astype({"zz": "float32"}); tr, te = d[d.end < w.CUT], d[d.end >= w.CUT]; del d; b = w.fit(w.begin(tr), tr.y.values, 0., 10.); a0, b0 = b(w.begin(tr), 0.), b(w.begin(te), 0.)
    X = lambda d, q: np.column_stack([q.astype("float32"), d.left.values.astype("float32"), d.zz.values, d[w.ALL].values.astype("float32")]); m = H(learning_rate=.03, max_iter=150, max_leaf_nodes=16, min_samples_leaf=3000, l2_regularization=100, random_state=0).fit(X(tr, a0), tr.y.values); q = np.clip(m.predict_proba(X(te, b0))[:, 1], .002, .998); pd.DataFrame(dict(v=np.log(q/(1-q))-b0), index=pd.MultiIndex.from_arrays([te.end, te.left])).to_parquet(FULL)
def show(n, m, days): lo, hi = likely(m.day, m.cents); print(f"  {n:52} {len(m):5} bets, cost {100*m.cost.mean():.0f}c, won {100*m.won.mean():.1f}%, {m.cents.mean():+.2f}c ({lo:+.1f} to {hi:+.1f}), ${m.usd.sum()/days:+.2f} a day at $10; since Sep {m[m.month >= '2026-09'].cents.mean():+.2f}c")
def pick(t, p, need):
    u, n = p-t.ask-fee(t.ask), (1-p)-(1-t.bid)-fee(1-t.bid); return np.where(np.maximum(u, n) < need, 0, np.where(u >= n, 1, -1))
if __name__ == "__main__":
    os.nice(15); t0 = time.time()
    if not FULL.exists(): teach(); print(f"taught in {time.time()-t0:.0f}s", flush=True)
    d = w.kalshi_rows(); early = d.month.values >= w.MONTHS[0]; t = d[early].reset_index(drop=True); days = t.day.nunique(); U = pd.read_parquet(FULL).v; y = t.y.values; G = {}; U2 = pd.read_parquet(S/"push.parquet")["Trees on everything"]
    ix = lambda k: pd.MultiIndex.from_arrays([d.close_ts.astype(int)-k*86400, d.left]); X2 = {"trees": np.nan_to_num(U.reindex(ix(0)).values)}; print("rows without a push:", round(float(U.reindex(ix(0)).isna().mean()), 4))
    for k in (7, 14, 21, 28, 35, 42, 56, 63, 70, 84): X2[f"wrong {k}"] = np.nan_to_num(U.reindex(ix(k)).values)
    X, at = w.lay(d, X2); P = {k: w.walk(d, X, at, [k]) for k in X2}; P["base"] = w.walk(d, X, at, []); p = P["trees"]; g = 1e4*(loss(P["base"], y)-loss(p, y)); k = 1e4*(loss(t.mid.values, y)-loss(p, y)); print("score on top of the Prediction bot's numbers", round(g.mean(), 2), likely(t.day, g).round(1), "| against Kalshi's price", round(k.mean(), 2), likely(t.day, k).round(1), "| right", round(100*np.mean((p >= .5) == (y == 1)), 2), "Kalshi", round(100*np.mean((t.mid.values >= .5) == (y == 1)), 2))
    m = bets(t, edge(t, p)); show("Trees and Kalshi's price together, 2c edge", m, days); show("Without the trees", bets(t, edge(t, P["base"])), days); show("Solo bot's rule", bets(t, solo(t)), days)
    print(" by month", {a: (len(b), round(b.cents.mean(), 1)) for a, b in m.groupby("month")}); m["left"] = t.left.loc[m.index]; print(" by minutes left", {a: (len(b), round(b.cents.mean(), 1)) for a, b in m.groupby("left")}); print(" by cost", {str(a): (len(b), round(b.cents.mean(), 1)) for a, b in m.groupby(pd.cut(m.cost, [0, .2, .4, .6, .8, 1]))})
    for e in (.01, .03, .04, .05, .07): show(f"needs {100*e:.0f}c edge instead", bets(t, pick(t, p, e)), days)
    z = t.assign(bid=t.bid-.01, ask=t.ask+.01); show("every price 1c worse, same choices", bets(z, edge(t, p)), days); show("every price 1c worse, chosen knowing it", bets(z, edge(z, p)), days)
    ok = t.ask_n.notna() & t.bid_n.notna() & (t.left > 1); s = np.where(ok, edge(t, p), 0); show("bought a whole minute late, same choices", bets(t.assign(bid=t.bid_n, ask=t.ask_n), s), days); show("  the same bets on time", bets(t, s), days)
    print(" trees from the wrong weeks (luck):", ", ".join(f"{(x := bets(t, edge(t, P[k]))).cents.mean():+.2f}c/{len(x)}" for k in P if k.startswith("wrong"))); pd.DataFrame(dict(ticker=t.ticker, left=t.left, p=p, base=P["base"])).to_parquet(S/"lead.parquet"); print(f"{time.time()-t0:.0f}s")

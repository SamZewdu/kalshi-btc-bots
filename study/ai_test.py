"""Do trends and other indicators help say which way a market ends? Learns on past months only, then scores the next month. Run from the study folder: uv run python ai_test.py"""
import sys, numpy as np, pandas as pd
from improve import load, fit
from common import D
def prices():
    c = pd.read_parquet(D/"long"/"coinbase.parquet").set_index("ts").coinbase; b = pd.read_parquet(D/"long"/"bitstamp.parquet").set_index("ts").bitstamp
    i = range(int(c.index.min()), int(c.index.max())+60, 60); return c.reindex(i).ffill(limit=2), b.reindex(i).ffill(limit=2)
def table():
    """One row per market per minute left, with every indicator measured the way the live page can measure it."""
    d = load(); d = d[(d.spread <= .0301)].copy(); c, b = prices(); s = np.log(c).diff().rolling(60, min_periods=30).std()*c      # a normal one-minute move, in dollars
    at = lambda x: d.ts.map(x).astype(float).values; ch = c.diff(); up, dn = ch.clip(lower=0).rolling(14).mean(), (-ch.clip(upper=0)).rolling(14).mean(); e5, e15 = c.ewm(span=5).mean(), c.ewm(span=15).mean(); hi, lo = c.rolling(60).max(), c.rolling(60).min()
    left = d.left.values; d["zz"] = np.clip(d.delta.values/(d.vol.values*np.sqrt(left-1+1/3)), -6, 6); d["t"] = left/10; p = d.mid.clip(.004, .996); d["q"] = np.log(p/(1-p))
    for n in (1, 5, 15, 60): d[f"r{n}n"] = np.clip(at(c.diff(n)/(s*np.sqrt(n))), -5, 5)
    d["rsi"] = at((up/(up+dn))-.5)*4; d["ema"] = np.clip(at((e5-e15)/s), -5, 5); d["range"] = at((c-lo)/(hi-lo)-.5)*2; d["newhi"] = at((c >= hi).astype(float)-(c <= lo).astype(float)); d["busy"] = np.clip(at(ch.rolling(5).std()/s), 0, 4)-1
    d["split"] = np.clip(at((c-b-(c-b).rolling(60).median())/s), -3, 3); pq = d.mid_prev.fillna(d.mid).clip(.004, .996); d["dq"] = np.clip(d.q-np.log(pq/(1-pq)), -3, 3)
    last = d.drop_duplicates("ticker").set_index("close_ts").yes; d["prev"] = d.close_ts.sub(900).map(last).map({True: 1., False: -1.}).fillna(0).values; d["y"] = d.yes.astype(float); return d.dropna(subset=["r60n", "rsi", "ema", "range", "busy", "split"])
SETS = {"distance": ["zz"], "trend": ["r1n", "r5n", "r15n", "r60n", "ema"], "turns": ["rsi", "range", "newhi"], "other": ["split", "prev"], "kalshi": ["q"], "kmove": ["dq"]}
def X(d, names):
    f = [np.ones(len(d))]
    for k in names:
        v = d[k].values; f += [v, v*d.t.values]
        if k in ("zz", "q"): f.append(v*np.abs(v)/3)
    return np.column_stack(f)
def walk(d, names, pred=None):
    """Each month is guessed by a model that has only seen earlier months."""
    m = pd.to_datetime(d.close_ts, unit="s").dt.strftime("%Y-%m").values; out = np.full(len(d), np.nan); A = X(d, names)
    for k in sorted(set(m))[2:]: tr, te = m < k, m == k; w = fit(A[tr], d.y.values[tr]); out[te] = 1/(1+np.exp(-A[te]@w))
    return out
def boot(day, x, n=1000):
    g = pd.DataFrame(dict(d=day, x=x)).groupby("d").x.agg(["sum", "count"]).values; r = np.random.default_rng(0); i = r.integers(0, len(g), (n, len(g))); s = g[i].sum(1); return np.percentile(s[:, 0]/s[:, 1], [2.5, 97.5])
if __name__ == "__main__":
    d = table(); C = dict(nothing_but_distance=["distance"], distance_trend=["distance", "trend"], distance_all=["distance", "trend", "turns", "other"], trend_only=["trend"], kalshi=["kalshi"], kalshi_distance=["kalshi", "distance"], kalshi_distance_trend=["kalshi", "distance", "trend"], everything=list(SETS))
    P = {k: walk(d, [f for s in v for f in SETS[s]]) for k, v in C.items()}; ok = ~np.isnan(P["kalshi"]); e = d[ok]; y = e.y.values; raw = e.mid.values; print(f"{e.ticker.nunique()} markets scored, {len(e)} looks, {e.day.min()} to {e.day.max()}")
    base = (raw-y)**2; print(f"{'Kalshi price itself':24} miss {base.mean():.4f}  right {np.mean((raw > .5) == (y == 1)):.1%}")
    for k, p in P.items():
        p = p[ok]; q = (p-y)**2; a, b = boot(e.day.values, 1e4*(base-q)); print(f"{k:24} miss {q.mean():.4f}  right {np.mean((p > .5) == (y == 1)):.1%}  better than Kalshi by {1e4*(base-q).mean():+.1f} ({a:+.1f} to {b:+.1f}) per 10,000")
    for L in (14, 12, 10, 8, 5, 3, 1):
        i = (e.left == L).values; print(L, "min left:", "  ".join(f"{n} {np.mean((v[i] > .5) == (y[i] == 1)):.1%}" for n, v in (("kalshi", raw), ("distance", P["nothing_but_distance"][ok]), ("distance+all", P["distance_all"][ok]), ("trend only", P["trend_only"][ok]), ("everything", P["everything"][ok]))))

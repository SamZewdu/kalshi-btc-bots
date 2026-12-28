"""Teaches the AI suggestion from every past market and saves its starting knowledge to bot/ai_model.json. Run from the study folder: uv run python ai_teach.py"""
import json, sys, numpy as np, pandas as pd; sys.path.insert(0, "..")
from ai_test import table, boot; from bot.ai import FULL, OWN, MODEL, fit
d = table(); d["flow"] = 0.; y = d.y.values; mon = pd.to_datetime(d.close_ts, unit="s").dt.strftime("%Y-%m").values
def X(d, names):
    t, out = d.left.values/10, [np.ones(len(d))]
    for k in names: v = d[k].values; out += [v, v*t]+([v*np.abs(v)/3] if k in ("zz", "q") else [])
    return np.column_stack(out)
def begin(names):
    """Starts from Kalshi's price if it's there, else from the distance. Everything else has to earn its say."""
    lab = ["1"]
    for k in names: lab += [k, k+"t"]+([k+"2"] if k in ("zz", "q") else [])
    lead = "q" if "q" in names else "zz"; return np.array([1. if l == lead else 0. for l in lab]), np.diag([100.]+[1000.]*(len(lab)-1))
out, P = {}, {}
for key, names in (("own", OWN), ("full", FULL)):
    A = X(d, names); w0, H = begin(names); p = np.full(len(y), np.nan)
    for k in sorted(set(mon))[2:]: a, b = mon < k, mon == k; p[b] = 1/(1+np.exp(-A[b]@fit(A[a], y[a], w0, H)))      # scored only on months it hadn't seen
    P[key] = p; w = fit(A, y, w0, H); q = 1/(1+np.exp(-A@w)); out[key] = dict(names=names, weights=[round(float(v), 6) for v in w], hold=[[round(float(v), 3) for v in r] for r in A.T@(A*(q*(1-q))[:, None])+H])
ok = ~np.isnan(P["full"]); e, ye = d[ok], y[ok] == 1; right = lambda p, i: float(np.mean((p[i] >= .5) == ye[i])); raw = e.mid.values; miss = lambda p: float(np.mean((p-ye)**2))
past = dict(markets=int(e.ticker.nunique()), taught=int(d.ticker.nunique()), since=d.day.min(), until=d.day.max(), miss=dict(ai=miss(P["full"][ok]), own=miss(P["own"][ok]), kalshi=miss(raw)), right={str(k): [right(P["full"][ok], i), right(raw, i), right(P["own"][ok], i)] for k in range(1, 15) for i in [(e.left == k).values]}, indicators={})
s = d.sort_values(["ticker", "ts"]); g = s.groupby("ticker"); was = lambda k: g[k].shift(1); seq = (s.ts-g.ts.shift(1) == 60).values; sg = np.sign; jump = s.mid-s.mid_prev
for k, v in dict(cross=np.where(seq & (sg(s.delta) != sg(was("delta"))) & (s.gap >= .25*s.vol), sg(s.delta), 0), high=np.where((s.newhi != 0) & (was("newhi").fillna(0) != s.newhi), s.newhi, 0), fast=np.where(s.r1n.abs() >= 2, sg(s.r1n), 0), run=np.where(seq & (s.r5n.abs() >= 1.5) & (was("r5n").abs() < 1.5), sg(s.r5n), 0),
                 turn=np.where(seq & (s.ema.abs() >= .15) & (was("ema").abs() < .15), sg(s.ema), 0), crowd=np.where(seq & (jump.abs() >= .2), sg(jump), 0)).items():
    x = s[v != 0]; u = v[v != 0] > 0; w = u == x.yes.values; m = np.where(u, x.mid, 1-x.mid); lo, hi = boot(x.day.values, 100*(w-m)); past["indicators"][k] = dict(n=len(x), right=round(float(w.mean()), 4), kalshi=round(float(m.mean()), 4), lo=round(float(lo), 2), hi=round(float(hi), 2)); print(k, past["indicators"][k])
a = P["full"][ok]; past["sure"] = [[lo, int(i.sum()), right(a, i)] for lo in (50, 55, 60, 70, 80, 90) for hi in [dict(zip((50, 55, 60, 70, 80, 90), (55, 60, 70, 80, 90, 101)))[lo]] for i in [(100*np.maximum(a, 1-a) >= lo) & (100*np.maximum(a, 1-a) < hi)]]
MODEL.write_text(json.dumps({**out, "past": past})); print({k: past[k] for k in ("markets", "taught", "miss", "right", "sure")}); print(dict(zip(["w"+str(i) for i in range(99)], out["full"]["weights"])))

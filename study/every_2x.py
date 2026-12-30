"""Sam asked on 29 Dec for the Every market bot to bet only at a 2x multiplier or higher: a side at 50¢ or less. Which side and moment loses least, still betting in every market?
One bet per market, $10, after fees, held to the end. Same data and months as study/every_market.py. Run: uv run --no-sync python study/every_2x.py"""
import sys, numpy as np, pandas as pd; sys.path[:0] = [".", "study", "research"]
from every_market import load
from judge import likely
from common import fee
def ready(d, most):
    """Each side's edge, only where its price is low enough. -9 where it isn't."""
    for s, c, e in (("up", d.ask, "up_edge"), ("down", 1-d.bid, "down_edge")): d[s+"_c"] = c; d[s+"_e"] = np.where((c <= most+1e-9) & (c > 0), d[e], -9.)
    d["e"] = d[["up_e", "down_e"]].max(axis=1); d["s"] = np.where(d.up_e >= d.down_e, 1, -1); d["c"] = np.where(d.s > 0, d.up_c, d.down_c); d["can"] = d.e > -9; d["ahead"] = (d.s > 0) == d.up; return d
def edge(e, a=14, b=1): return lambda d: d.can & d.ok & (d.e >= e) & d.left.between(b, a)
def by(k, least=0.): return lambda d: d.can & (d.left <= k) & (d.c >= least)
def lead(a, b): return lambda d: d.can & d.ok & d.ahead & d.left.between(b, a)      # the side Bitcoin is on, and still 50¢ or less
WAYS = {**{f"the 2x side with {k} left": [by(k)] for k in (14, 12, 10, 8, 5, 3, 1)}, **{f"edge {100*e:g}¢, else with {k} left": [edge(e), by(k)] for e in (.02, .01, 0.) for k in (14, 12, 10, 8, 5, 3, 1)},
        **{f"edge falling 2¢, 1¢, 0¢, -1¢ by {n} left, else with {k} left": [edge(.02), edge(.01, n+4), edge(0., n+2), edge(-.01, n), by(k)] for n, k in ((10, 8), (10, 5), (8, 5), (8, 3), (6, 3))},
        **{f"edge 2¢, Bitcoin's side while 2x, else with {k} left": [edge(.02), lead(13, 1), by(k)] for k in (10, 8, 5)}, **{f"edge 2¢, else with {k} left at {100*c:g}¢ or more, else 1 left": [edge(.02), by(k, c), by(1)] for k, c in ((14, .4), (14, .45), (10, .3), (10, .4), (8, .3))}}
# second round. The first showed that dollars matter more than cents here: $10 buys 70 contracts of a 14¢ long shot, so waiting makes each bet a worse one. These buy early, near 50¢
near = lambda k, c, a=14: lambda d: d.can & d.left.between(k, a) & (d.c >= c)
for c in (.40, .43, .45, .47):
    for k in (13, 12, 10): WAYS[f"edge 2¢, first at {100*c:g}¢ or more until {k} left, else then"] = [edge(.02), near(k, c), by(k)]
for k in (13, 12, 10, 8): WAYS[f"edge 2¢, Bitcoin's side while 2x until {k} left, else then"] = [edge(.02), lead(14, k), by(k)]
for e in (.0, -.01, -.02): WAYS[f"edge {100*e:g}¢, else with 13 left"] = [edge(e), by(13)]
def play(d, way):
    w = np.full(len(d), -1)
    for i, f in enumerate(way): w[np.asarray(f(d)) & (w < 0)] = i
    b = d.assign(part=w)[w >= 0].drop_duplicates("ticker").copy(); b["won"] = (b.s > 0) == b.yes; b["cents"] = 100*(b.won-b.c-fee(b.c)); b["usd"] = b.cents/b.c/10; return b
def line(name, B, total):
    a = pd.concat(B.values()); lo, hi = likely(a.day, a.cents); u = a.sort_values("close_ts").usd.cumsum().values; fall = (np.maximum.accumulate(np.r_[0, u])[1:]-u).max(); days = a.day.nunique()
    return a.usd.sum()/days, f"{name:58} in {len(a)/total:6.1%}, won {a.won.mean():.1%}, paid {100*a.c.mean():.1f}¢, {a.cents.mean():+.2f}c ({lo:+.2f} to {hi:+.2f}), ${a.usd.sum()/days:+.2f} a day, worst fall ${fall:,.0f} | "+" ".join(f"{n} {b.cents.mean():+.2f}c ${b.usd.sum()/b.day.nunique():+.2f}" for n, b in B.items())+" | parts "+" ".join(f"{i}:{len(x)}:{x.cents.mean():+.2f}" for i, x in a.groupby("part"))
if __name__ == "__main__":
    S = {n: load(n) for n in ("last", "exam", "learn")}; total = sum(d.ticker.nunique() for d in S.values())
    for most in (.5, 1/1.2, 1/1.5, 1/2.5, 1/3):
        for d in S.values(): ready(d, most)
        R = sorted((line(w, {n: play(d, way) for n, d in S.items()}, total) for w, way in WAYS.items()), reverse=True); print(f"\n== at most {100*most:.1f}¢, {1/most:.1f}x or more"); [print(r[1]) for r in (R if most == .5 else R[:3])]

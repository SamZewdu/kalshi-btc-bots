"""Sam asked on 29 Dec for a bot that bets in every single market and tries its best. Which way of never sitting out loses least, or makes most? One bet per market, $10, after fees, held to the end.
The ways were written down before looking. The prediction's weights were learned on June to December, so its honest months are December to June ("last" and "exam"). Run: uv run --no-sync python study/every_market.py"""
import json, sys, numpy as np, pandas as pd; sys.path[:0] = [".", "study", "research"]
from judge import data, likely
from common import D, fee
W = np.array(json.loads(open("bot/predict_model.json").read())["weights"]); LAST = None
def chance(d):      # bot/predict.py's chance(), for a whole table
    p = d.mid.clip(.004, .996); q = np.log(p/(1-p)); t = d.left/10; x = [1+0*t, t]
    for v in (q, q*q.abs()/3, ((d.delta+d.basis)/(d.vol*np.sqrt((d.left-1+1/3).clip(lower=.1)))).clip(-6, 6), (d.basis/d.vol).clip(-3, 3), d.split.clip(-3, 3)): x += [v, v*t]
    return 1/(1+np.exp(-(q+sum(a*b for a, b in zip(x, W)))))
def load(n):
    d = data(n); d = d[d.left.between(1, 14)].sort_values(["close_ts", "ts"]).copy(); d["split"] = d.split.fillna(0); d["p"] = chance(d); d["up_edge"] = d.p-d.ask-fee(d.ask); d["down_edge"] = d.bid-d.p-fee(1-d.bid); d["edge"] = d[["up_edge", "down_edge"]].max(axis=1); d["best"] = np.where(d.up_edge >= d.down_edge, 1, -1); d["btc"] = np.where(d.up, 1, -1); d["fav"] = np.where(d.mid >= .5, 1, -1); d["ok"] = d.spread <= .0301; return d
def price(d, side): return np.where(side > 0, d.ask, 1-d.bid)
def at(k): return lambda d: d.left <= k
early = lambda d: d.ok & d.left.between(8, 11) & (d.z.abs() >= 1) & (d.cost < 1/1.2); late = lambda d: d.ok & d.left.between(1, 5) & (d.gap >= 300) & (d.z.abs() >= 1) & (d.cost >= 1/1.2)
sure = lambda k, g: lambda d: (d.left <= k) & (np.maximum(d.ask, 1-d.bid) >= g)      # one side is nearly settled: buy it before nobody sells it any more
pred = lambda e: lambda d: d.ok & (d.edge >= e)
# each way: [(when it buys, which side)], checked every minute from 14 left. The first that fits buys
WAYS = {**{f"Bitcoin's side with {k} left": [(at(k), "btc")] for k in (14, 10, 8, 5, 3, 1)}, "Kalshi's favorite with 14 left": [(at(14), "fav")], "Kalshi's favorite with 5 left": [(at(5), "fav")], "the underdog with 14 left": [(at(14), "dog")], "prediction's best side with 10 left": [(at(10), "best")],
        "early rule, else Bitcoin's side with 7 left": [(early, "btc"), (at(7), "btc")], "early rule, else Bitcoin's side with 1 left": [(early, "btc"), (at(1), "btc")], "early rule, else a side at 97¢ from 7 left, else 1 left": [(early, "btc"), (sure(7, .97), "fav"), (at(1), "best")],
        "early, late, else 1 left": [(early, "btc"), (late, "btc"), (at(1), "best")], "early, late, a side at 97¢ from 7, else 1 left": [(early, "btc"), (late, "btc"), (sure(7, .97), "fav"), (at(1), "best")],
        "prediction 2¢ better, early, a side at 97¢ from 7, else 1 left": [(pred(.02), "best"), (early, "btc"), (sure(7, .97), "fav"), (at(1), "best")], "prediction 2¢ better, a side at 97¢ from 7, else 1 left": [(pred(.02), "best"), (sure(7, .97), "fav"), (at(1), "best")],
        "early, a side at 95¢ from 14, else 1 left": [(early, "btc"), (sure(14, .95), "fav"), (at(1), "best")], "early, a side at 97¢ from 14, else 1 left": [(early, "btc"), (sure(14, .97), "fav"), (at(1), "best")], "early, a side at 98¢ from 14, else 1 left": [(early, "btc"), (sure(14, .98), "fav"), (at(1), "best")],
        "early, a side at 97¢ from 7, else 3 left": [(early, "btc"), (sure(7, .97), "fav"), (at(3), "best")], "early, a side at 97¢ from 7, else 5 left": [(early, "btc"), (sure(7, .97), "fav"), (at(5), "best")]}
# second round, after the first showed that the prediction's "best side" ends up buying long shots late: the same ways, but the last resort is the side that is ahead
for g in (.90, .93, .95, .97):
    for k in (1, 2, 3): WAYS[f"early, late, a side at {100*g:.0f}¢ from 7, else the one ahead with {k} left"] = [(early, "btc"), (late, "btc"), (sure(7, g), "fav"), (at(k), "btc")]
for g in (.90, .95): WAYS[f"prediction 2¢, early, late, a side at {100*g:.0f}¢ from 7, else the one ahead with 1 left"] = [(pred(.02), "best"), (early, "btc"), (late, "btc"), (sure(7, g), "fav"), (at(1), "btc")]
def play(d, way):
    side = np.zeros(len(d)); which = np.full(len(d), -1)
    for i, (when, who) in enumerate(way): m = np.asarray(when(d)) & (which < 0); side[m] = (-d.fav if who == "dog" else d[who]).values[m]; which[m] = i
    b = d.assign(side=side, part=which)[which >= 0].drop_duplicates("ticker").copy(); b["c"] = price(b, b.side); b["won"] = (b.side > 0) == b.yes; b["cents"] = 100*(b.won-b.c-fee(b.c)); b["usd"] = b.cents/b.c/10; return b
if __name__ == "__main__":
    S = {n: load(n) for n in ("last", "exam", "learn")}
    for w, way in WAYS.items():
        B = {n: play(d, way) for n, d in S.items()}; a = pd.concat(B.values()); lo, hi = likely(a.day, a.cents); u = a.groupby("day").usd.sum().sort_index().cumsum(); fall = (np.maximum.accumulate(np.r_[0, u])[1:]-u).max()
        print(f"{w:64} bets in {len(a)/sum(d.ticker.nunique() for d in S.values()):4.0%} of markets, won {a.won.mean():.1%}, paid {100*a.c.mean():.1f}¢, {a.cents.mean():+.2f}c ({lo:+.2f} to {hi:+.2f}), ${a.usd.sum()/a.day.nunique():+.2f} a day, worst fall ${fall:.0f} | "+" ".join(f"{n} {b.cents.mean():+.2f}c ${b.usd.sum()/b.day.nunique():+.2f}" for n, b in B.items())+" | parts "+" ".join(f"{len(x)}:{x.cents.mean():+.2f}" for _, x in a.groupby("part")))

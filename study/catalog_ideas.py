"""Ideas from the bots in botforkalshi.com's catalog that we hadn't tried, on past markets. The rules were fixed before looking and copied from each bot's own code.
Prices are once a minute, Kalshi's fee is included, bets hold to the end unless it says so. All these markets have been used in earlier tests, so a good number is a lead, not proof.
Run: uv run --no-sync python study/catalog_ideas.py"""
import sys, math, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
import improve; from improve import maker; from common import D, fee, boot
KEYS = ("oldest", "older", "long"); cdf = np.vectorize(lambda x: .5*(1+math.erf(x/math.sqrt(2))))
def part(k):
    improve.L = D/k; d = improve.load(); d["part"] = k
    m = pd.read_parquet(D/k/"markets.parquet"); m = m[m.result.isin(["yes", "no"])].drop_duplicates("close_ts").set_index("close_ts").result
    d["before"] = (d.close_ts-900).map(m)                                    # how the market just before this one ended
    d["r15"] = d.ts.map(pd.read_parquet(D/k/"coinbase.parquet").set_index("ts").coinbase.pipe(lambda c: c.reindex(range(int(c.index.min()), int(c.index.max())+60, 60)).ffill(limit=2)).pipe(lambda c: c-c.shift(15)))
    g = d.groupby("ticker"); d["jump"] = d.mid-d.mid_prev; d["wider"] = d.spread-g.spread.shift(1)
    return d
d = pd.concat([part(k) for k in KEYS], ignore_index=True).sort_values("ts")
d["fair"] = cdf(d.delta/(d.vol*np.sqrt(np.maximum(d.left-2/3, .1))))          # AstroTick's chance: no drift, and the price that counts is a 60-second average
OK = (d.spread <= .0301)
def buy(x, up, most=1.0):      # buys at once, the first time the rule fits
    x = x.assign(side_up=up[x.index]); x["cost"] = np.where(x.side_up, x.ask, 1-x.bid); x["win"] = x.side_up == x.yes; x["pnl"] = x.win-x.cost-fee(x.cost); return x[x.cost <= most+1e-9].drop_duplicates("ticker")
def show(n, x):
    if len(x) < 30: print(f"{n:62} only {len(x)} bets"); return
    lo, hi = boot(x); print(f"{n:62} {len(x):6} bets  won {x.win.mean():.1%}  paid {100*x.cost.mean():.1f}¢  {100*x.pnl.mean():+.1f}¢ ({100*lo:+.1f} to {100*hi:+.1f})  "+" ".join(f"{k} {100*g.pnl.mean():+.1f}" for k, g in x.groupby("part", sort=False)))
print(f"{d.ticker.nunique()} markets, {d.day.min()} to {d.day.max()}\n\nMain rule at Normal, for comparison"); show("Main rule (Coinbase's price)", buy(d[OK & d.left.between(8, 11) & (d.z.abs() >= 1) & (d.cost < 1/1.2)], d.up))
print("\nsimple-kalshi-bot: go by the last market and by momentum, right after the open"); a = d[OK & (d.left == 14) & d.before.notna()]; prev, mom, m15 = d.before == "yes", d.r1 > 0, d.r15 > 0
show("same side as the last market", buy(a, prev)); show("Bitcoin's last minute", buy(a, mom)); show("Bitcoin's last 15 minutes", buy(a, m15)); both = a[(prev == mom)[a.index]]
show("last market and last minute agree, 55¢ or less", buy(both, prev, .55)); w = d[OK & d.before.notna()]; show("same side as the last market, wait for 45¢ or less", buy(w, prev, .45)); t = both.drop_duplicates("ticker").ticker; show("both agree, wait for 45¢ or less", buy(w[w.ticker.isin(set(t))], prev, .45))
print("\nAstroTick: bet against a side at 85¢ or more when its own chance is 10¢ lower"); up_rich = (d.bid >= .85) & (d.fair <= d.bid-.10); dn_rich = (1-d.ask >= .85) & (1-d.fair <= 1-d.ask-.10); f = d[OK & (up_rich | dn_rich) & (d.left >= 2)]
show("buying at once", buy(f, dn_rich)); f = f.assign(side_up=dn_rich[f.index])
for n, s in (("waiting, any trade at our price fills it", False), ("waiting, the price must go past ours", True)): show(n, maker(f, s).drop_duplicates("ticker"))
print("\nAstroTick: wait at the best price on the favorite, 70 to 90¢"); up = d.bid.between(.70, .90); dn = (1-d.ask).between(.70, .90); f = d[OK & (up | dn) & (d.left >= 2)]; f = f.assign(side_up=up[f.index])
for n, s in (("any trade at our price fills it", False), ("the price must go past ours", True)): show(n, maker(f, s).drop_duplicates("ticker"))
show("the same, buying at once", buy(f, up))
print("\nkalshi-trading-bot (danielsilvaperez): the side Bitcoin moved to over 5 minutes, by 0.05% or more"); f = d[OK & d.left.between(2, 14) & (d.r5.abs() >= .0005*d.px)]; b = buy(f, d.r5 > 0); show("hold to the end", b)
q = d[["ticker", "ts", "bid", "ask"]].merge(b[["ticker", "ts", "side_up", "cost"]].rename(columns={"ts": "t0"}), on="ticker"); q = q[q.ts > q.t0]; q["sell"] = np.where(q.side_up, q.bid, 1-q.ask); h = q[(q.sell <= q.cost-.12) | (q.sell >= q.cost+.08)].drop_duplicates("ticker").set_index("ticker").sell
s = b.ticker.map(h); e = b.copy(); k = s.notna(); e.loc[k, "pnl"] = (s-b.cost-fee(b.cost)-fee(s))[k]; show("its exits: 12¢ stop loss, 8¢ profit", e)
print("\nbayesian-spike-detector: bet against a 5¢+ jump in a minute while the gap between buy and sell price widens"); f = d[d.left.between(2, 13) & (d.jump.abs() >= .05) & (d.wider >= .0099)]; show("buying the other side", buy(f, d.jump < 0)); f = d[OK & d.left.between(2, 13) & (d.jump.abs() >= .05) & (d.wider <= 0)]; show("the opposite case, no widening: follow the jump", buy(f, d.jump > 0))

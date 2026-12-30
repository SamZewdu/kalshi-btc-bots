"""Sam's question of 29 Dec: when should a stop loss sell, when the profit is back to 0 or when BTC is about to cross the target again? Follows study/sell_early.py: same bets, one look a minute,
sold at the price a buyer was really offering, second fee paid. The ways were fixed before looking. These markets have all been used before, so a good number is a lead, not proof.
Run: uv run --no-sync python study/stop_loss.py"""
import contextlib, io, sys, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
with contextlib.redirect_stdout(io.StringIO()): import sell_early as S
from common import fee
def ways(Q):
    Q["net"] = Q.sell-fee(Q.sell)-Q.paid-fee(Q.paid); g = Q.groupby("ticker"); Q["best"] = g.net.cummax().groupby(Q.ticker).shift(1)      # what selling would make after both fees, and the most it was before this look
    Q["speed"] = g.lead_usd.diff().groupby(Q.ticker).rolling(3, min_periods=1).mean().droplevel(0)       # dollars a minute over the past 3 minutes, + is good for the bet
    zero = lambda up: (Q.best >= up) & (Q.net <= 0); cross = Q.lead < 0; soon = lambda m: (Q.lead_usd+m*Q.speed.fillna(0)) < 0
    return {"profit back to 0, any profit first": zero(1e-9), "profit back to 0, up 5¢ first": zero(.05), "profit back to 0, up 10¢ first": zero(.10), "BTC crossed the target": cross, "BTC on course to cross within a minute": soon(1), "BTC on course to cross within 2 minutes": soon(2),
            "whichever comes first: 0 (up 5¢ first) or crossed": zero(.05) | cross, "crossed, and the bet is under what it paid": cross & (Q.net <= 0), "crossed by half a normal move": Q.lead < -.5}
def run(title, B, Q):
    S.B, S.Q = B, Q; S.hold = B.win-B.cost-fee(B.cost); S.R = np.random.default_rng(0); print(f"\n{title}: {len(B)} bets, won {B.win.mean():.1%}, paid {100*B.cost.mean():.1f}¢"); S.show("hold to the end", S.hold); Q["later"] = Q.groupby("ticker").sell.shift(-1); W = ways(Q)
    for n, ok in W.items(): S.show(n, *S.sell(ok))
    print("  sold a minute later")
    for n, ok in W.items(): S.show(n, *S.sell(ok & Q.later.notna(), "later"))
    print("  sold at, against how often those would have won")
    for n, ok in W.items(): h = Q[ok & (Q.sell >= .01)].drop_duplicates("ticker"); print(f"{n:50} {100*h.sell.mean():.1f}¢, fee {100*fee(h.sell).mean():.1f}¢, would have won {100*B.win.reindex(h.ticker).mean():.1f}%")

def late(d): return d.left.between(1, 5) & (d.gap >= 300) & (d.z.abs() >= 1) & (d.cost >= 1/1.2) & (d.spread <= .0301)
run("Main's early rule (the same bets as Solo's)", S.B, S.Q)
P = [S.one(k, late) for k in S.KEYS]; run("Main's late rule", pd.concat([p[1] for p in P]).sort_values("close_ts").set_index("ticker"), pd.concat([p[2] for p in P]).sort_values(["ticker", "ts"]))
def dip(d):      # the Dip bot: the early rule's pick, bought once that side is 5¢ cheaper and BTC is still half a normal move ahead
    f = d[S.solo(d)].sort_values("ts").drop_duplicates("ticker").set_index("ticker"); t = d.ticker
    return (d.ts > t.map(f.ts)) & (d.up == t.map(f.up)) & (d.cost <= t.map(f.cost)-.05+1e-9) & (d.z.abs() >= .5) & (d.left >= 1) & (d.spread <= .0301)
P = [S.one(k, dip) for k in S.KEYS]; run("The Dip bot's bets", pd.concat([p[1] for p in P]).sort_values("close_ts").set_index("ticker"), pd.concat([p[2] for p in P]).sort_values(["ticker", "ts"]))

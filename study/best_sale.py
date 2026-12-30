"""Sam asked on 29 Dec for the best moment for the Main bot to sell: not at every small dip, but before a bet is lost. Hundreds of selling rules on Main's past early and late bets, looking once a minute.
A rule is picked on some months and scored on others. The score is growth when each bet is 10% of the portfolio, as with real bets, because that counts both profit and big falls. Kalshi's second fee is paid.
Run: uv run --no-sync python study/best_sale.py"""
import contextlib, io, itertools, sys, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
with contextlib.redirect_stdout(io.StringIO()): import buy_back as Y
S, T, fee = Y.S, Y.T, Y.fee; SHARE = .10
def bets():
    out = []
    for name, f in (("early", S.solo), ("late", T.late)):
        B, Q = Y.table(f); B, Q = B.reset_index(), Q.reset_index(drop=True); B["rule"] = name; Q["rule"] = name; out.append((B, Q))
    B = pd.concat([x[0] for x in out]).sort_values(["close_ts", "rule"]).drop_duplicates("ticker"); keep = B.set_index("ticker").rule; Q = pd.concat([x[1] for x in out]); Q = Q[Q.rule == Q.ticker.map(keep)].sort_values(["ticker", "ts"]).reset_index(drop=True); B = B.set_index("ticker"); return B, Q
B, Q = bets(); g = Q.groupby("ticker"); Q["move"] = (Q.lead_usd/(Q.lead*np.sqrt(Q.left))).abs()      # one normal minute, in dollars
for w in (1, 2, 3, 5): Q[f"v{w}"] = g.lead_usd.diff().groupby(Q.ticker).rolling(w, min_periods=1).mean().droplevel(0).fillna(0)
Q["next"] = g.sell.shift(-1); Q["n"] = Q.ticker.map({t: i for i, t in enumerate(B.index)}); Q["net"] = Q.sell-Q.paid
cost, win = B.cost.values, B.win.values.astype(float); hold = (win-cost-fee(cost))/cost; day = B.day.values; PART = np.where(B.day < "2026-04-01", 0, np.where(B.day < "2026-07-01", 1, np.where(B.day < "2026-10-01", 2, 3))); PN = ["Dec-Mar", "Apr-Jun", "Jul-Sep", "Oct-Dec"]
n, sell, nxt, ok0 = Q.n.values, Q.sell.values, Q.next.values, Q.sell.values >= .01
def result(ok, late=False):
    ok = ok & ok0 & (~np.isnan(nxt) if late else True); i = np.flatnonzero(ok); _, first = np.unique(n[i], return_index=True); i = i[first]; r = hold.copy(); k = n[i]; s = nxt[i] if late else sell[i]; r[k] = (s-cost[k]-fee(cost[k])-fee(s))/cost[k]; return r, k
lead, left, net, move = Q.lead_usd.values, Q.left.values, Q.net.values, Q.move.values
def rule(m, w, near, floor, stop, least): return (lead+m*Q[f"v{w}"].values < near*move) & (sell >= floor) & (net <= -stop) & (left >= least)
GRID = [x for x in itertools.product((0, .5, 1, 1.5, 2, 3), (1, 2, 3, 5), (-.5, 0, .5), (0, .1, .2, .3), (-1, 0, .1, .2, .3), (1, 2, 3)) if x[0] or x[1] == 3]; NOW = (1, 3, 0, 0, -1, 1)
def growth(r): return np.log1p(SHARE*r)
def fall(r): t = np.r_[0, growth(r).cumsum()]; return 1-np.exp((t-np.maximum.accumulate(t)).min())
def say(name, r, k=None, m=None):
    m = np.ones(len(r), bool) if m is None else m; print(f"{name:58} growth per bet {100*growth(r[m]).mean():+.3f}%  $10 bets ${10*r[m].sum():+6.0f}  worst fall {fall(r[m]):.0%}"+("" if k is None else f"  sold {m[k].sum()}, {win[k][m[k]].mean():.0%} would have won")+"  by period "+" ".join(f"{100*growth(r[m & (PART == p)]).mean():+.3f}" for p in range(4) if (m & (PART == p)).any()))
def lead_over(a, b):      # days drawn again
    x = pd.DataFrame(dict(d=day, v=growth(a)-growth(b))).groupby("d").v.agg(["sum", "count"]).values; i = np.random.default_rng(0).integers(0, len(x), (4000, len(x))); s = x[i].sum(1); return 100*np.percentile(s[:, 0]/s[:, 1], [2.5, 97.5])
if __name__ == "__main__":
    print(len(B), "bets", {p: int((PART == i).sum()) for i, p in enumerate(PN)}, len(GRID), "rules"); R = [result(rule(*x)) for x in GRID]; L = [result(rule(*x), True) for x in GRID]; G = np.array([growth(r) for r, _ in R]); GL = np.array([growth(r) for r, _ in L]); both = (G+GL)/2; me = GRID.index(NOW)
    print("rule: (minutes ahead, minutes of speed, normal moves from the target, lowest price it sells at, how far under what it paid, fewest minutes left)"); say("hold", hold); say("today's rule", *R[me]); say("today's rule, sold a minute later", *L[me])
    print("\nbest ten on everything (luck helps these)"); order = np.argsort(-both.mean(1))
    for i in order[:10]: say(str(GRID[i]), *R[i]); say("    a minute later", *L[i])
    print(f"\ntoday's rule ranks {int(np.flatnonzero(order == me)[0])+1} of {len(GRID)}"); a, b = lead_over(R[order[0]][0], R[me][0]); print(f"best against today's: {100*(G[order[0]]-G[me]).mean():+.3f}% a bet ({a:+.3f} to {b:+.3f})")
    print("\npicked on the other periods, scored on this one: growth per bet"); T1 = np.zeros((4, 4))
    pick = np.zeros(len(B)); pl = pick.copy()
    for p in range(4): o = PART != p; i = int(both[:, o].mean(1).argmax()); t = ~o; pick[t], pl[t] = G[i, t], GL[i, t]; print(f"  {PN[p]:8} {str(GRID[i]):34} picked {100*G[i, t].mean():+.3f}  today's {100*G[me, t].mean():+.3f}  hold {100*growth(hold)[t].mean():+.3f} | late: picked {100*GL[i, t].mean():+.3f} today's {100*GL[me, t].mean():+.3f}")
    print(f"  all      picked {100*pick.mean():+.3f} today's {100*G[me].mean():+.3f} hold {100*growth(hold).mean():+.3f} | late: picked {100*pl.mean():+.3f} today's {100*GL[me].mean():+.3f}")
    print("\nchanging one thing in today's rule")
    for j, vals in enumerate(((0, .5, 1, 1.5, 2, 3), (1, 2, 3, 5), (-.5, 0, .5), (0, .1, .2, .3), (-1, 0, .1, .2, .3), (1, 2, 3))):
        for v in vals:
            x = list(NOW); x[j] = v; x = tuple(x)
            if x in GRID and x != NOW: i = GRID.index(x); a, b = lead_over(R[i][0], R[me][0]); say(str(x), *R[i]); print(f"      against today's {100*(G[i]-G[me]).mean():+.3f} ({a:+.3f} to {b:+.3f}), late {100*(GL[i]-GL[me]).mean():+.3f}")
    r, k = R[me]; print("\ntoday's rule by what a buyer still paid: sold, average price, would have won"); s = Q[rule(*NOW) & ok0].drop_duplicates("ticker")
    for a, b in ((0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1)): z = s[(s.sell >= a) & (s.sell < b)]; print(f"  {100*a:.0f} to {100*b:.0f}¢: {len(z)}, {100*z.sell.mean():.1f}¢ less a fee of {100*fee(z.sell).mean():.1f}¢, {B.win[z.ticker].mean():.1%}")

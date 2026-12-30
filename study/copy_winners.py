"""Would copying Polymarket's biggest Bitcoin 15-minute winners have made money on Kalshi? Run after study/fetch_poly.py: uv run python study/copy_winners.py
Winners are picked on the 30 days before each day, and copied on that day only, so no pick ever sees its own test. A trade counts as known 20 seconds after it happened (live, half show up within 11 and nearly all within 19), and the copy pays Kalshi's asking price at the next full minute, plus the fee.
The settings are chosen on the first half of the test days (dev). The second half (exam) is for two rules fixed before looking at it."""
import sys, itertools, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
from common import D, fee, boot
P, DELAY, BACK, MIN = D/"poly", 20, 30, 100      # seconds; days; markets a wallet needs in those days
def day(f):
    """One row per wallet, market and minute: shares and dollars."""
    out = P/"agg"/f.name
    if not out.exists():
        d = pd.read_parquet(f, columns=["start", "ts", "wallet", "up", "buy", "size", "price"]); s = np.where(d.buy, 1, -1)*d["size"]; d["wallet"] = d.wallet.astype(str)
        d["k"] = np.clip(np.ceil((d.ts+DELAY-d.start)/60), 0, 15).astype("int8"); d["u"] = np.where(d.up, s, 0.); d["dn"] = np.where(d.up, 0., s); d["cash"] = -s*d.price
        out.parent.mkdir(exist_ok=True); d.groupby(["start", "wallet", "k"], as_index=False)[["u", "dn", "cash"]].sum().to_parquet(out)
    return pd.read_parquet(out)
def load():
    fs = sorted(f for f in P.glob("2*.parquet") if (P/f"m_{f.name}").exists())
    with ThreadPoolExecutor(4) as p: d = pd.concat(p.map(day, fs), ignore_index=True)
    m = pd.concat([pd.read_parquet(P/f"m_{f.name}", columns=["start", "up_won"]) for f in fs]); d = d.merge(m, on="start"); d["wallet"] = d.wallet.astype("category"); d["w"] = d.wallet.cat.codes
    return d, d.wallet.cat.categories
def kalshi():
    m = pd.read_parquet(D/"long"/"markets.parquet"); m = m[m.result.isin(["yes", "no"])]; q = pd.read_parquet(D/"long"/"quotes.parquet", columns=["ticker", "ts", "bid", "ask"]).merge(m[["ticker", "close_ts", "result"]], on="ticker")
    q["start"] = q.close_ts-900; q["k"] = ((q.ts-q.start)//60).astype(int); q = q[(q.k >= 1) & (q.k <= 14) & (q.bid > 0) & (q.ask < 1) & (q.ask-q.bid <= .03+1e-9)]; return q[["start", "k", "bid", "ask", "result"]].drop_duplicates(["start", "k"])
def profits(d):
    g = d.groupby(["w", "start"], as_index=False).agg(u=("u", "sum"), dn=("dn", "sum"), cash=("cash", "sum"), won=("up_won", "first")); g["pnl"] = g.cash+np.where(g.won, g.u, g.dn); g["day"] = g.start//86400; return g
def picks(g, today, how, n):
    x = g[(g.day >= today-BACK) & (g.day < today)].groupby("w").pnl.agg(["sum", "count", "std"]); x = x[(x["count"] >= MIN) & (x["sum"] > 0)]
    return x.assign(t=x["sum"]/(x["std"]*np.sqrt(x["count"]))).nlargest(n, "sum" if how == "profit" else "t").index
def signals(d, w, days):
    """Net shares on Up for each followed wallet at each minute -> per market and minute: how many are on Up less Down, how many hold anything, and net dollars' share."""
    x = d[d.w.isin(w) & (d.start//86400).isin(days)]; x = x.assign(net=x.u-x.dn).pivot_table(index=["start", "w"], columns="k", values="net", aggfunc="sum").reindex(columns=range(15)).fillna(0).cumsum(axis=1); big = x.where(x.abs() >= 5, 0)
    s = np.sign(big).groupby(level=0).sum().stack().rename("votes"); n = (big != 0).groupby(level=0).sum().stack().rename("n"); a = big.groupby(level=0).sum().stack(); b = big.abs().groupby(level=0).sum().stack().replace(0, np.nan)
    return pd.concat([s, n, (a/b).fillna(0).rename("share")], axis=1).rename_axis(["start", "k"]).reset_index()
def bets(s, q, rule, first, last):
    kind, need = rule; x = s.merge(q, on=["start", "k"]); x = x[(15-x.k <= first) & (15-x.k >= last)]; v = x.votes if kind == "votes" else x.share.where(x.n >= 2, 0); x = x[v.abs() >= need].sort_values(["start", "k"]).drop_duplicates("start"); up = (x.votes if kind == "votes" else x.share) > 0
    c = np.where(up, x.ask, 1-x.bid); x = x.assign(cost=c, win=up == (x.result == "yes")); x["pnl"] = x.win-x.cost-fee(x.cost); x["day"] = x.start//86400; return x[(x.cost > .02) & (x.cost < .98)]
def line(b):
    if len(b) < 30: return f"{len(b):6d} bets  too few"
    lo, hi = boot(b); return f"{len(b):6d} bets  won {b.win.mean():5.1%}  cost {b.cost.mean():.3f}  {100*b.pnl.mean():+6.2f}c ({100*lo:+.1f} to {100*hi:+.1f})"
def follow(d, g, how, n, days, seed=None):
    out = []
    for t in days:
        w = picks(g, t, how, n)
        if seed is not None:      # the same number of wallets, picked by chance from the equally busy ones
            c = g[(g.day >= t-BACK) & (g.day < t)].groupby("w").size(); w = np.random.default_rng(seed*1000+t%1000).choice(c[c >= MIN].index, len(w), replace=False)
        out.append(signals(d[d.start//86400 == t], w, [t]))
    return pd.concat(out)
if __name__ == "__main__":
    d, names = load(); g = profits(d); q = kalshi(); all_days = sorted(set(g.day)); test = [t for t in all_days if t-BACK >= all_days[0] and t in set(q.start//86400)]; half = len(test)//2; dev, exam = test[:half], test[half:]
    f = lambda t: pd.Timestamp(t*86400, unit="s").strftime("%d %b"); print(f"{len(all_days)} days, {g.start.nunique()} markets, {g.w.nunique()} wallets. Dev {f(dev[0])} to {f(dev[-1])}, exam {f(exam[0])} to {f(exam[-1])}\n")
    print("Do winners keep winning? Picked on 30 days, then the next 7 days, their own profit before fees:")
    for how in ("profit", "steady"):
        r = [(len(w := picks(g, t, how, 20)), (y := g[(g.day >= t) & (g.day < t+7) & g.w.isin(w)].groupby("w").pnl.sum()).gt(0).mean(), y.sum()) for t in test[::7] if t+7 <= all_days[-1]+1]; print(f"  top 20 by {how}: {np.mean([a[1] for a in r]):.0%} still in profit, together ${np.mean([a[2] for a in r]):,.0f} a week over {len(r)} weeks")
    r = [g[(g.day >= t) & (g.day < t+7) & g.w.isin((c := g[(g.day >= t-BACK) & (g.day < t)].groupby('w').size())[c >= MIN].index)].groupby("w").pnl.sum().gt(0).mean() for t in test[::7] if t+7 <= all_days[-1]+1]; print(f"  all equally busy wallets: {np.mean(r):.0%} in profit\n")
    rules = [("votes", 2), ("votes", 4), ("votes", 6), ("share", .5), ("share", .8)]; windows = [(14, 8), (11, 3), (7, 1)]; res = []
    combos = list(itertools.product(("profit", "steady"), (10, 20, 50)))
    with ThreadPoolExecutor(3) as p: sig = dict(zip(combos, p.map(lambda c: follow(d, g, *c, dev), combos)))
    for c in combos:
        for r in rules:
            for w in windows: b = bets(sig[c], q, r, *w); res.append((b.pnl.mean() if (ok := len(b) >= 150 and b.day.nunique() >= .75*len(dev)) else -9, b.pnl.mean()/b.pnl.std()*np.sqrt(len(b)) if ok else -9, c, r, w, b))
    res.sort(key=lambda x: -x[1]); fair = [x for x in res if x[0] > -9]; print(f"Dev: {len(res)} settings, {len(fair)} with at least 150 bets on most days, {sum(x[0] > 0 for x in fair)} of those made money after fees. All of those:")
    for x in fair: print("  ", x[2], x[3], x[4], line(x[5]))
    if "exam" in sys.argv:      # both fixed after the first half and before looking at the second, 29 Dec 2026
        for what, c, r, w in (("The best of the first half", ("steady", 20), ("votes", 2), (11, 3)), ("The most literal reading: the 20 biggest by dollars", ("profit", 20), ("votes", 4), (14, 8))):
            x = follow(d, g, *c, exam); print(f"\nExam, one look. {what}: {c} {r} {w}\n   {line(bets(x, q, r, *w))}"); late = q.assign(k=q.k-1); print("    bought a minute later:", line(bets(x, late, r, *w)))
            with ThreadPoolExecutor(3) as p: z = list(p.map(lambda s: bets(follow(d, g, *c, exam, s), q, r, *w), range(6)))
            print("    equally busy wallets picked by chance, 6 draws:", ", ".join(f"{100*b.pnl.mean():+.1f}c over {len(b)}" for b in z))

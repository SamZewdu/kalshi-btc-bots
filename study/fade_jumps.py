"""Sam's question, 28 Dec 2026: after a fast jump to a new 1-hour high, does betting Down pay, because BTC falls back? And betting Up after a fast drop to a 1-hour low?
Written down before any result was looked at. THE TEST: BTC moved at least 2 normal 5-minute moves in 5 minutes and is at its 1-hour high (or low), 3 to 14 minutes left, buy the other side at the price on offer, once per market, hold to the end.
Everything else printed is there to see whether that answer depends on the details, not to pick a better rule. April to December 2026; these months were used by earlier searches. December 2025 to March 2026 is left out because only markets with a big gap were downloaded there.
   uv run --with scikit-learn python study/fade_jumps.py"""
import sys, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
from evolve import D, table, fee
NEED = ["ticker", "ts", "left", "day", "close_ts", "yes", "bid", "ask", "bid_n", "ask_n", "r1n", "r5n", "newhi", "z"]
def boot(day, x, n=3000): g = pd.DataFrame(dict(d=day, x=x)).groupby("d").x.agg(["sum", "count"]).values; i = np.random.default_rng(0).integers(0, len(g), (n, len(g))); s = g[i].sum(1); return np.percentile(s[:, 0]/s[:, 1], [2.5, 97.5])
def signals(d, size=2., by="r5n", high=True, lo=3, hi=14, way=0):
    k = d.left.between(lo, hi) & (d[by].abs() >= size) & ((d.newhi == np.sign(d[by])) if high else True)
    if way: k &= np.sign(d[by]) == way
    return d[k].sort_values("ts").drop_duplicates("ticker")
def score(x, against=True, late=False):
    up = (x.r5n < 0) if against else (x.r5n > 0); a, b = (x.ask_n, x.bid_n) if late else (x.ask, x.bid); c = pd.Series(np.where(up, a, 1-b), x.index); ok = c.between(.02, .98); c, w, day = c[ok], (up == x.yes)[ok], x.day[ok]; p = 100*(w-c-fee(c)); return c, w, day, p
def say(name, x, **k):
    c, w, day, p = score(x, **k)
    if len(c) < 20: return print(f"{name:52} {len(c)} bets, too few")
    lo, hi = boot(day, p); print(f"{name:52} {len(c):5} bets  won {w.mean():5.1%} needed {(c+fee(c)).mean():5.1%}  {p.mean():+5.2f}c ({lo:+.1f} to {hi:+.1f})  $10 bets ${(10/c*p/100).sum():+.0f}")
def btc():
    """BTC alone, on every minute since December 2025: what it does after a jump, in normal moves. Plus means it carried on, minus means it fell back."""
    c = pd.concat([pd.read_parquet(D/f/"coinbase.parquet") for f in ("oldest", "older", "long")]).drop_duplicates("ts").set_index("ts").coinbase.sort_index(); c = c.reindex(range(int(c.index.min()), int(c.index.max())+60, 60)).ffill(limit=2); s = np.log(c).diff().rolling(60, min_periods=30).std()*c
    j = c.diff(5)/(s*5**.5); top = (c >= c.rolling(60).max()).astype(int)-(c <= c.rolling(60).min()).astype(int); k = (j.abs() >= 2) & (top == np.sign(j)); t = np.flatnonzero(k.values); keep = []; last = -99
    for i in t:
        if i-last >= 15: keep.append(i); last = i
    x = c.index[keep]; print(f"\nBTC itself after {len(x)} such jumps ({pd.Timestamp(x[0], unit='s'):%b %Y} to {pd.Timestamp(x[-1], unit='s'):%b %Y})")
    for n in (2, 5, 10, 14): f = (np.sign(j)*(c.shift(-n)-c)/(s*n**.5)).loc[x].dropna(); lo, hi = boot(pd.to_datetime(f.index, unit="s").date, f.values); print(f"  {n:2} minutes later: lower than the peak minute {np.mean(f < 0):.1%} of the time, average move {f.mean():+.3f} normal moves ({lo:+.3f} to {hi:+.3f})")
if __name__ == "__main__":
    d = pd.concat([table(D/f)[NEED] for f in ("older", "long")]); print(d.ticker.nunique(), "markets", d.day.min(), d.day.max()); x = signals(d)
    print("\nTHE TEST"); say("Bet against it", x); say("  after a jump: bet Down", signals(d, way=1)); say("  after a drop: bet Up", signals(d, way=-1)); say("The opposite: go with it", x, against=False)
    print("\nDo the details matter?"); say("against, one minute later", x.dropna(subset=["bid_n"]), late=True)
    for z in (1.5, 2.5, 3.): say(f"against, at least {z:g} normal moves", signals(d, z))
    say("against, any place, not only a 1-hour high or low", signals(d, high=False))
    for a, b in ((10, 14), (6, 9), (3, 5)): say(f"against, {a} to {b} minutes left", signals(d, lo=a, hi=b))
    print("\nBy month"); [say(f"  {m}", g) for m, g in x.groupby(x.day.str[:7])]
    c, w, day, p = score(x); print("\nIs Kalshi's price for the other side fair? By what it cost")
    for a, b in ((.02, .1), (.1, .2), (.2, .35), (.35, .5), (.5, .98)): k = (c >= a) & (c < b); print(f"  {100*a:.0f} to {100*b:.0f}c: {k.sum():4} bets, cost {100*c[k].mean():.1f}c, won {w[k].mean():.1%}, {p[k].mean():+.1f}c after fees") if k.sum() else None
    q = pd.concat([pd.read_parquet(D/f/"quotes.parquet", columns=["ticker", "ts", "bid", "ask"]) for f in ("older", "long")]).drop_duplicates(["ticker", "ts"]); print("\nBuying the other side, then selling it again instead of holding")
    for n in (2, 5):
        y = signals(d, lo=n+1).assign(want=lambda v: v.ts+60*n).merge(q.rename(columns=dict(ts="want", bid="b2", ask="a2")), on=["ticker", "want"]).dropna(subset=["a2", "b2"]); up = y.r5n < 0; c = np.where(up, y.ask, 1-y.bid); s = np.where(up, y.b2, 1-y.a2); ok = (c > .02) & (c < .98) & (s > 0) & (s < 1); g = 100*(s-c-fee(c)-fee(s))[ok]; lo, hi = boot(y.day.values[ok], g); print(f"  sell {n} minutes later: {ok.sum()} bets, {g.mean():+.2f}c ({lo:+.1f} to {hi:+.1f}) after both fees, price rose {np.mean(s[ok] > c[ok]):.0%} of the time")
    btc()

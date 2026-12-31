"""Can the last minute be worked out better than Kalshi's price does? Kalshi settles on the average of the final 60 seconds, so part of the answer is already fixed.
Its own line gives that average every second. Undoing the average gives the price for each second, using only what was known at that moment. Rules fixed before looking.
A bet pays what the next real buyer of that side paid, 0.5 to 3 seconds after the decision, at most 1 cent above the last price seen, plus the fee. One bet per market, held to the end.
First: study/last_minute_fetch.py. Run: uv run --no-sync python study/last_minute.py [folder]"""
import sys, json, math, pathlib, datetime as dt, numpy as np, pandas as pd, concurrent.futures as cf
F = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "data/last_minute"); LOOKS, MARGINS, DELAY = range(50, 2, -1), (.01, .02, .03, .05, .10), 1
fee = lambda p: .07*p*(1-p); cdf = lambda x: .5*(1+math.erf(x/math.sqrt(2)))
def undo(A):
    """The price each second from its 60-second average. Every second repeats 60 seconds later plus a known change, so only the first minute has to be guessed: the smoothest one."""
    n = len(A); D = np.diff(60*A); C = np.zeros(n+59)
    for j in range(60, n+59): C[j] = C[j-60]+D[j-60]
    step = np.diff(C); ph = np.arange(len(step)) % 60; mean = np.bincount(ph, step, 60)/np.bincount(ph, minlength=60)
    first = np.r_[0, np.cumsum(-mean[:59])]; first += A[0]-first.mean(); return C+first[np.arange(n+59) % 60]
def one(a):
    r = json.loads((F/f"{a.ticker}.json").read_text()); L = r["line"]; t0 = L[0][0]; A = np.array([v for _, v in L], float)
    if len(A) != 3601 or L[-1][0] != a.close_ts or not (np.diff([t for t, _ in L]) == 1).all(): return None
    T = sorted((dt.datetime.fromisoformat(x[0].replace("Z", "+00:00")).timestamp()-a.close_ts, float(x[1]) if x[3] == "yes" else round(1-float(x[1]), 4), float(x[2]), x[3] == "yes") for x in r["trades"]); side = {u: [x for x in T if x[3] == u] for u in (True, False)}
    yes, K, looks, bets = a.result == "yes", float(a.floor_strike), [], {}
    for left in LOOKS:
        n = 3601-left-DELAY; R = undo(A[:n]); now = R[-1]; locked = R[len(R)-max(0, 60-left-DELAY):] if left+DELAY < 60 else R[:0]; m = 60-len(locked)      # m seconds of the final average are still to come
        q = np.diff(R[-900::5]); sig = q.std()/math.sqrt(5); d = np.arange(1, m+1); sd = sig*math.sqrt(((2*(m-np.arange(m))-1)*d).sum())/60; p = cdf(((locked.sum()+m*now)/60-K)/max(sd, 1e-9))
        seen = {u: next((x[1] for x in reversed(side[u]) if -left-3 < x[0] <= -left), None) for u in (True, False)}; looks.append((left, p, seen[True], seen[False]))
        for u in (True, False):
            c = seen[u]
            if c is None or not 0 < c < 1: continue
            edge = (p if u else 1-p)-c-fee(c)
            for g in MARGINS:
                if g in bets or edge <= g: continue
                f = next((x for x in side[u] if -left+.5 <= x[0] <= -left+3), None)
                if f and f[1] <= c+.0101: bets[g] = (left, u, f[1], f[2], u == yes, p if u else 1-p)
    said = pd.to_numeric(str(a.expiration_value).replace(",", ""), errors="coerce"); return dict(ticker=a.ticker, close=a.close_ts, yes=yes, off=A[-1]-said, looks=looks, bets=bets)
def rng(v, d): g = pd.DataFrame(dict(v=v, d=d)).groupby("d").v.agg(["sum", "count"]).values; i = np.random.default_rng(0).integers(0, len(g), (4000, len(g))); s = g[i].sum(1); return np.percentile(100*s[:, 0]/s[:, 1], [2.5, 97.5])
if __name__ == "__main__":
    m = pd.read_parquet(F/"markets.parquet"); have = {f.stem for f in F.glob("KX*.json")}; m = m[m.ticker.isin(have)]
    with cf.ProcessPoolExecutor() as x: R = [r for r in x.map(one, [r for _, r in m.iterrows()], chunksize=8) if r]
    off = np.abs([r["off"] for r in R]); print(f"{len(R)} markets, {pd.to_datetime(min(r['close'] for r in R), unit='s'):%d %b} to {pd.to_datetime(max(r['close'] for r in R), unit='s'):%d %b}. The line's last point against Kalshi's settlement: within 1 cent {np.nanmean(off <= .0101):.1%}")
    print("\nWho was closer, the sums or Kalshi's price? (0 is perfect, only looks where both sides just traded)")
    for left in (50, 45, 40, 30, 20, 15, 10, 5):
        z = [(p, (u+1-d)/2, r["yes"]) for r in R for l, p, u, d in r["looks"] if l == left and u and d]; p, k, y = map(np.array, zip(*z)); print(f"  {left:2} seconds left, {len(z):5} looks: the sums {np.mean((p-y)**2):.4f}, Kalshi's price {np.mean((k-y)**2):.4f}")
    z = pd.DataFrame([(r["close"]//86400, r["ticker"], (p-r["yes"])**2, ((u+1-d)/2-r["yes"])**2) for r in R for _, p, u, d in r["looks"] if u and d], columns=["d", "t", "s", "k"]); w = (z.s-z.k).groupby(z.t).agg(["sum", "count"]).values; i = np.random.default_rng(0).integers(0, len(w), (4000, len(w))); b = w[i].sum(1); lo, hi = np.percentile(b[:, 0]/b[:, 1], [2.5, 97.5])
    print(f"  all {len(z)} looks in {z.t.nunique()} markets: the sums {z.s.mean():.4f}, Kalshi's price {z.k.mean():.4f}, difference {(z.s-z.k).mean():+.4f} ({lo:+.4f} to {hi:+.4f})")
    print("\nBuying when the sums beat the price and the fee by more than")
    for g in MARGINS:
        b = [(r["close"]//86400, *r["bets"][g]) for r in R if g in r["bets"]]
        if len(b) < 20: print(f"  {100*g:.0f}¢: only {len(b)} bets"); continue
        d = pd.DataFrame(b, columns=["day", "left", "up", "cost", "size", "won", "p"]); d["pnl"] = d.won-d.cost-fee(d.cost); lo, hi = rng(d.pnl, d.day); half = d.day < d.day.median()
        print(f"  {100*g:2.0f}¢: {len(d):4} bets, won {d.won.mean():.1%}, the sums said {d.p.mean():.1%}, paid {100*d.cost.mean():.1f}¢, {100*d.pnl.mean():+.1f}¢ a contract ({lo:+.1f} to {hi:+.1f}), first half {100*d.pnl[half].mean():+.1f}, second {100*d.pnl[~half].mean():+.1f}; per $10 {10*(d.pnl/d.cost).mean():+.2f}, middle seconds left {d.left.median():.0f}, middle size {d['size'].median():.0f}")

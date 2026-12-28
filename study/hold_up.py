"""How has the Solo bot's locked rule held up on every past market? Run from the project folder: uv run --with scikit-learn python study/hold_up.py
Locked at 12:40 PM on 28 Dec 2026, before any December 2025 to March 2026 result was looked at. The rule is the one in bot/solo.py. Those oldest months are scored once and never used to pick anything.
The stretches that count as fair tests: `oldest`, `older` (the final exam) and the half of 30 Jun to 25 Nov that no search used. The rest helped to pick the rule."""
import sys, json, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
from evolve import D, BASE, STAKE, table, grid, entries, fee
def bets(folder):
    d = table(D/folder); tick, G = grid(d); j, s, c = entries(BASE, G); k = j >= 0; win = (s[k] > 0) == tick.yes.values[k]; c = c[k]
    return tick[k].assign(cost=c, won=win, cents=100*(win-c-fee(c)), usd=STAKE/c*(win-c-fee(c)), left=14-j[k]).sort_values("close_ts")
def boot(b, n=4000):
    g = b.groupby("day").cents.agg(["sum", "count"]).values; i = np.random.default_rng(0).integers(0, len(g), (n, len(g))); s = g[i].sum(1); x = s[:, 0]/s[:, 1]; return np.percentile(x, [2.5, 97.5]), (x <= 0).mean()
def falls(b):
    t = b.usd.cumsum().values; peak = np.maximum.accumulate(np.r_[0, t]); drop = (peak[1:]-t).max(); run = best = 0
    for w in b.won: run = 0 if w else run+1; best = max(best, run)
    last = now = 0; top = 0; since = b.close_ts.iloc[0]; long = 0
    for x, ts in zip(t, b.close_ts):
        if x > top: top = x; since = ts
        long = max(long, (ts-since)/86400)
    return drop, best, long
def say(name, b):
    (lo, hi), p = boot(b); d, r, l = falls(b); days = (b.close_ts.max()-b.close_ts.min())/86400
    print(f"{name:34} {len(b):5} bets  won {b.won.mean():.1%} needed {(b.cost+fee(b.cost)).mean():.1%}  {b.cents.mean():+.2f}c ({lo:+.1f} to {hi:+.1f})  chance it's a loser {p:.1%}  ${b.usd.sum():+.0f}, ${b.usd.sum()/days:+.2f}/day  worst fall ${d:.0f}, losses in a row {r}, longest without a new high {l:.0f} days, worst day ${b.groupby('day').usd.sum().min():.0f}")
    return dict(n=len(b), cents=b.cents.mean(), lo=lo, hi=hi, p=p, usd=b.usd.sum(), drop=d, row=r, long=l)
if __name__ == "__main__":
    out = D/"evolve"/"hold_up.json"; B = {k: bets(k) for k in ("oldest", "older", "long")}; un = set(pd.read_parquet(D/"long"/"search"/"untouched.parquet").ticker); L = B["long"]; half = L[L.ticker.isin(un)]; R = {}
    fair = pd.concat([B["oldest"], B["older"], half]).sort_values("close_ts"); every = pd.concat(B.values()).sort_values("close_ts")
    for k, b in {"Dec 2025 to Mar 2026 (new)": B["oldest"], "Apr to Jun (final exam)": B["older"], "Jun 30 to Nov, never-searched half": half, "ALL FAIR TESTS TOGETHER": fair, "Markets that helped pick the rule": L[~L.ticker.isin(un)], "EVERYTHING": every}.items(): R[k] = say(k, b)
    print("\nby month"); every["month"] = every.day.str[:7]
    for k, b in every.groupby("month"): (lo, hi), p = boot(b) if len(b) > 14 else ((np.nan, np.nan), np.nan); print(f"  {k} {len(b):4} bets, won {b.won.mean():.1%} needed {(b.cost+fee(b.cost)).mean():.1%}, {b.cents.mean():+.1f}c, ${b.usd.sum():+.0f}")
    sd = every.cents.std(); m = fair.cents.mean(); n = fair.usd.values; r = np.random.default_rng(1); print(f"\none bet swings by {sd:.0f}c; to see {m:.1f}c clearly (range above zero 80% of the time) takes about {((1.96+.84)*sd/m)**2:.0f} bets")
    recent = every[every.day >= "2026-10-01"]; print("bets a day since October", round(len(recent)/recent.day.nunique(), 1))
    for k in (50, 100, 200, 300, 600, 1000): x = r.choice(n, (20000, k)); t = x.sum(1); c = np.c_[np.zeros(20000), x.cumsum(1)]; dd = (np.maximum.accumulate(c, 1)-c).max(1); print(f"  next {k} bets, if the future is like the fair tests: behind {np.mean(t < 0):.0%} of the time, middle ${np.median(t):+.0f}, middle 90% ${np.percentile(t, 5):+.0f} to ${np.percentile(t, 95):+.0f}, falls $150+ from a peak {np.mean(dd >= 150):.0%}")
    out.write_text(json.dumps(R, default=float, indent=1)); every.drop(columns=["close_ts"]).to_csv(D/"evolve"/"hold_up_bets.csv", index=False)

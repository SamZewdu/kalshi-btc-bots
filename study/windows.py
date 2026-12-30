"""Which minutes are best to bet in? Main's two rules, moved to every minute and every window, on a year of past markets. Changes no bot.
   uv run --no-sync --offline python study/windows.py"""
import sys; sys.path[:0] = [".", "study", "research"]
import numpy as np, pandas as pd
from judge import data, likely
from common import fee
d = pd.concat([data(n) for n in ("last", "exam", "learn")]).drop_duplicates(["ticker", "left"]); d = d[(d.spread <= .0301) & d.left.between(1, 14)].sort_values(["close_ts", "ts"]); d["c"] = 100*d.pnl; d["usd"] = 10/d.cost*d.pnl
DAYS = np.array(sorted(d.day.unique())); W = [(a, b) for a in range(14, 0, -1) for b in range(a, 0, -1)]; ahead = d.z.abs() >= 1
RULES = {"early": (ahead & (d.cost < 1/1.2), (11, 8)), "late": (ahead & (d.gap >= 300) & (d.cost >= 1/1.2), (5, 1))}
def show(x): lo, hi = likely(x.day, x.c); return f"{len(x):6} bets  won {100*x.win.mean():5.1f}%  {x.c.mean():+5.2f}c ({lo:+5.1f} to {hi:+5.1f})  1c worse {x.c.mean()-1:+5.2f}c  ${x.usd.sum()/len(DAYS):+5.2f} a day"
def take(x, w): return x[x.left.between(w[1], w[0])].drop_duplicates("ticker")      # the first chance in each market
def daily(b, k): return b.groupby("day")[k].sum().reindex(DAYS, fill_value=0.).values
if __name__ == "__main__":
    print(f"{d.ticker.nunique()} markets, {DAYS[0]} to {DAYS[-1]}, {len(DAYS)} days. Rows per minute left:", d.left.value_counts().sort_index(ascending=False).to_dict())
    print("\nThe side Bitcoin is on, at any price, one minute at a time")
    for n in range(14, 0, -1): print(f"{n:3} left", show(d[d.left == n]))
    for name, (ok, now) in RULES.items():
        x = d[ok]; print(f"\n== {name} rule, one minute at a time")
        for n in range(14, 0, -1):
            y = x[x.left == n]; h = [y[y.day < "2026-06-30"].c.mean(), y[y.day >= "2026-06-30"].c.mean()]; print(f"{n:3} left", show(y), f" halves {h[0]:+.1f} {h[1]:+.1f}") if len(y) > 30 else print(f"{n:3} left  only {len(y)} bets")
        T = {w: take(x, w) for w in W}; T = {w: b for w, b in T.items() if len(b) >= 300}; C = np.array([daily(b, "c") for b in T.values()]); N = np.array([b.groupby("day").size().reindex(DAYS, fill_value=0).values for b in T.values()]); U = np.array([daily(b, "usd") for b in T.values()]); K = list(T); me = K.index(now)
        print(f"-- {len(K)} windows. Now {now}: {show(T[now])}"); cents = C.sum(1)/N.sum(1); usd = U.mean(1)
        for what, v in (("cents a contract", cents), ("dollars a day", usd)): print("best by", what); [print("   ", K[i], show(T[K[i]])) for i in np.argsort(-v)[:6]]
        if name == "early":
            print("some plain ones"); [print("   ", w, show(T[w])) for w in ((14, 12), (14, 8), (14, 1), (11, 5), (11, 1), (7, 5), (7, 6), (5, 1), (4, 1)) if w in T]
        # Is the best window's lead over today's more than luck? Days drawn again 3,000 times, with every window's true lead set to zero
        g = np.random.default_rng(0).integers(0, len(DAYS), (3000, len(DAYS)))
        for what, lead, sim in (("dollars", usd-usd[me], lambda i: U[:, i].mean(1)-U[me, i].mean()), ("cents", cents-cents[me], lambda i: C[:, i].sum(1)/np.maximum(N[:, i].sum(1), 1)-C[me, i].sum()/max(N[me, i].sum(), 1))):
            S = np.array([sim(i) for i in g])-lead; se = S.std(0)+1e-9; se[me] = 1e9; t = lead/se; b = int(t.argmax()); print(f"clearest lead in {what}: {K[b]} by {lead[b]:+.2f} ({lead[b]-1.96*se[b]:+.2f} to {lead[b]+1.96*se[b]:+.2f}); luck alone gives a lead this clear in {np.mean((S/se).max(1) >= t[b]):.0%} of tries")
        # Each month uses the window that did best in all the months before it
        mon = np.array([s[:7] for s in DAYS]); R = {k: [] for k in ("best cents before", "best dollars before", "today's window")}; picks = []
        for m in sorted(set(mon))[4:]:
            tr, te = mon < m, mon == m; n = N[:, tr].sum(1); c = np.where(n >= 100, C[:, tr].sum(1)/np.maximum(n, 1), -99); a, b = int(c.argmax()), int(U[:, tr].mean(1).argmax()); picks.append(f"{m}: {K[a]} / {K[b]}")
            for k, i in zip(R, (a, b, me)): R[k].append((C[i, te].sum(), N[i, te].sum(), U[i, te].sum(), te.sum()))
        print("picked from earlier months, scored on the next"); print("   ", "  ".join(picks))
        for k, v in R.items(): v = np.array(v); s = v.sum(0); print(f"    {k:20} {s[1]:.0f} bets {s[0]/s[1]:+.2f}c ${s[2]/s[3]:+.2f} a day; months by cents", " ".join(f"{a/max(b, 1):+.1f}" for a, b in v[:, :2]))

"""Sam's question of 29 Dec: skip markets when Bitcoin is jumpy, or bet less then and more when it's calm? Measures, cut-offs and bet sizes fixed before looking.
Bets: the Solo bot's rule (the main rule at Normal, on Coinbase's price), and the late rule beside it. Each measure is ranked against the same measure over the 14 days before, so nothing from the future is used. 0 = calmest, 1 = jumpiest.
All these markets have been used before, so a good number is a lead, not proof. Run: uv run --no-sync python study/volatility.py"""
import sys, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
import improve; from common import D, fee
KEYS, R = ("oldest", "older", "long"), np.random.default_rng(0)
NAMES = dict(hour="past hour's movement", now="past 5 minutes' movement", burst="5 minutes against the hour", spike="biggest minute of the hour", day="past day's movement")
def measures(c):
    r = np.log(c).diff(); h, f = r.rolling(60, min_periods=30).std(), (r**2).rolling(5, min_periods=4).mean()**.5
    x = pd.DataFrame(dict(hour=h, now=f, burst=f/h, spike=r.abs().rolling(60, min_periods=30).max()/h, day=r.rolling(1440, min_periods=720).std())); g = x.iloc[::15]      # every 15 minutes is plenty to rank against
    return x, g
def rank(x, g, ts):
    out = {}
    for k in NAMES: v, t = g[k].values, g.index.values; out[k] = [np.nan if len(p := v[(t < s) & (t >= s-14*86400)][~np.isnan(v[(t < s) & (t >= s-14*86400)])]) < 96*3 or np.isnan(x[k].get(s, np.nan)) else (p < x[k][s]).mean() for s in ts]
    return out
M, T = [], []
for k in KEYS:
    improve.L = D/k; d = improve.load(); d["part"] = k; d = d[d.spread <= .0301].sort_values("ts"); z = d.z.abs()
    c = pd.read_parquet(D/k/"coinbase.parquet").set_index("ts").coinbase; x, g = measures(c.reindex(range(int(c.index.min()), int(c.index.max())+60, 60)).ffill(limit=2))
    for name, S, box in (("main", d[d.left.between(8, 11) & (z >= 1) & (d.cost < 1/1.2)], M), ("late", d[d.left.between(1, 5) & (z >= 1) & (d.gap >= 300) & (d.cost >= 1/1.2)], T)): b = S.drop_duplicates("ticker").copy(); b = b.assign(**{"r_"+m: v for m, v in rank(x, g, b.ts.values).items()}); box.append(b)
M, T = (pd.concat(v).sort_values("ts").reset_index(drop=True) for v in (M, T))
def rng(num, den, day):
    g = pd.DataFrame(dict(a=np.asarray(num), b=np.asarray(den), d=np.asarray(day))).groupby("d")[["a", "b"]].sum().values; s = g[R.integers(0, len(g), (4000, len(g)))].sum(1); return np.percentile(s[:, 0]/s[:, 1], [2.5, 97.5])
def fall(u): t = np.cumsum(u); return (np.maximum.accumulate(np.r_[0, t])[1:]-t).max()
for name, B in (("MAIN RULE", M), ("LATE RULE", T)):
    B = B.dropna(subset=["r_"+k for k in NAMES]).reset_index(drop=True); print(f"\n{name}: {len(B)} bets, {B.day.min()} to {B.day.max()}, won {B.win.mean():.1%}, {100*B.pnl.mean():+.2f}c a contract")
    for k, n in NAMES.items():
        print(f" by {n}"); q = pd.cut(B["r_"+k], [-.01, .2, .4, .6, .8, 1], labels=["calmest fifth", "2", "3", "4", "jumpiest fifth"])
        for a, g in B.groupby(q, observed=True):
            if len(g) < 20: print(f"  {a:15} {len(g)} bets"); continue
            lo, hi = rng(100*g.pnl, np.ones(len(g)), g.day); print(f"  {a:15} {len(g):4} bets won {g.win.mean():.1%} needed {(g.cost+fee(g.cost)).mean():.1%} {100*g.pnl.mean():+.2f}c ({lo:+.1f} to {hi:+.1f}) | " + " ".join(f"{p} {100*g.pnl[g.part == p].mean():+.1f}" for p in KEYS if (g.part == p).any()))
    if name != "MAIN RULE": continue
    print("\n BET SIZES, all scaled so the same total is bet as at $10 each. diff = cents earned per $1 bet, against the same bet every time")
    e, day = (B.pnl/B.cost).values, B.day.values; base = e.mean()
    SIZE = {"same bet every time": lambda r: np.ones(len(r)), "skip the jumpiest fifth": lambda r: (r <= .8)*1., "skip the jumpiest third": lambda r: (r <= 2/3)*1., "half in the jumpiest third, 1.5x in the calmest": lambda r: np.where(r > 2/3, .5, np.where(r < 1/3, 1.5, 1)), "sliding: 2x at the calmest to 0 at the jumpiest": lambda r: 2*(1-r), "the opposite: 0 at the calmest to 2x at the jumpiest": lambda r: 2*r}
    for k, n in NAMES.items():
        print(f" by {n}")
        for s, f in SIZE.items():
            w = np.asarray(f(B["r_"+k].values), float); w = w/w.mean(); u = 10*w*e
            if s == "same bet every time":
                if k == "hour": print(f"  {s:52} ${u.sum():+5.0f} worst fall ${fall(u):4.0f} worst day ${pd.Series(u).groupby(day).sum().min():4.0f}")
                continue
            a, b = rng(100*(w-1)*e, np.ones(len(e)), day); sh = np.array([fall(10*w[i]*e[i]) for i in (R.permutation(len(e)) for _ in range(300))]); print(f"  {s:52} ${u.sum():+5.0f} worst fall ${fall(u):4.0f} (typical in shuffled order ${np.median(sh):.0f}) worst day ${pd.Series(u).groupby(day).sum().min():4.0f} | diff {100*((w-1)*e).mean():+.2f}c ({a:+.2f} to {b:+.2f}) | bets kept {(w > 0).mean():.0%} | " + " ".join(f"{p} {100*((w-1)*e)[(B.part == p).values].mean():+.1f}" for p in KEYS))
    print("  same bet, typical worst fall in shuffled order", round(np.median([fall(10*e[R.permutation(len(e))]) for _ in range(300)])))
    print(" how often it bets: share of markets by past hour's movement", {str(a): int(n) for a, n in pd.cut(B.r_hour, 5).value_counts().sort_index().items()}); print(" how big a gap it needs, calmest and jumpiest fifth: $", *(round((g.vol*np.sqrt(g.left)).mean()) for g in (B[B.r_hour <= .2], B[B.r_hour > .8])))
print("\nTHE VERY JUMPIEST, looked at after the results above"); B = M.dropna(subset=["r_hour", "r_now"])
for k in ("hour", "now"):
    for t in (.9, .95, .98): g = B[B["r_"+k] > t]; lo, hi = rng(100*g.pnl, np.ones(len(g)), g.day); print(f"  top {1-t:.0%} by {NAMES[k]:26} {len(g):4} bets won {g.win.mean():.1%} {100*g.pnl.mean():+.2f}c ({lo:+.1f} to {hi:+.1f})")

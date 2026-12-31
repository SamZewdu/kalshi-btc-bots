"""Would the evidence check (bot/coach.py) have helped, and how often would luck fool it? Also saves what it needs from the past year: bot/coach_past.json and bot/chance_past.npz.
   uv run --no-sync --offline python study/coach_test.py"""
import sys, json; sys.path[:0] = [".", "study", "research"]
import numpy as np, pandas as pd; from judge import data
from bot import coach, chance, dip, eager; from bot.strategy import load_config
D = pd.concat([data(k) for k in ("last", "exam", "learn")], ignore_index=True).drop_duplicates(["ticker", "left"]); D = D[D.left.between(1, 14) & (D.spread <= .0301)].sort_values(["close_ts", "ts"]).reset_index(drop=True)
k = D.month.values; full = np.full(len(D), np.nan); args = lambda i: (D.z.values[i], D.left.values[i].astype(float), D.mid.values[i], D.y.values[i])
for m in sorted(set(k)):      # the Chance bot as it would have been: taught each month on the six before it
    if m < "2026-04": continue
    w = coach.teach(*args((k < m) & (k >= str(pd.Period(m)-6)))); i = k == m; z, l, p, _ = args(i); q = np.log(np.clip(p, .004, .996)/(1-np.clip(p, .004, .996))); z = np.clip(z, -6, 6); t = l/10
    full[i] = 1/(1+np.exp(-np.column_stack([np.ones(len(z)), z, z*t, z*abs(z)/3, q, q*t, q*abs(q)/5])@w))
d = coach.tidy(pd.DataFrame(dict(ticker=D.ticker, day=D.day, left=D.left, exact=D.left.astype(float), gap=D.delta, move=D.vol, up_cost=D.ask, down_cost=1-D.bid, yes=D.yes, chance=full)))
cfg = load_config(); T = {b: coach.table(b, d[d.day >= ("2026-04-01" if b == "chance" else "2025-12-15")], cfg) for b in ("main",)+coach.MOVES}
for b, t in T.items(): print(b, len(t["days"]), "days:", ", ".join(f"{h} {v[:, 0].mean():+.2f}/{t['bets'][h]}" for h, v in t["usd"].items()))
def walk(t, b, first, base="Normal", U=None):
    """Monthly decisions from `first` on, with the days before it as the past. -> changes, dollars a day against never changing"""
    U = U or t["usd"]; days = np.array(t["days"]); a = days < first; now, ch, gain = base, [], 0.; rate = {h: t["bets"][h]/len(days) for h in U}
    for m in sorted({x[:7] for x in days[~a]}):
        s = ~a & (days < m); new = dict(days=list(days[s]), bets={h: int(rate[h]*s.sum()) for h in U}, usd={h: v[s] for h, v in U.items()}); r = coach.compare(b, new, dict(usd={h: v[a] for h, v in U.items()}), now)
        if r and r[0]["ok"]: now = r[0]["how"]; ch.append((m, now))
        i = np.char.startswith(days.astype(str), m); gain += (U[now][i, 0]-U[base][i, 0]).sum()
    return ch, gain/(~a).sum()
print("\nThe past walked through month by month")
for b, t in T.items():
    for base in ("Normal", "Very eager", "Very careful"): print(f"  {b:7} starting at {base:12}", *walk(t, b, "2026-07-01", base))
g = np.random.default_rng(0); print("\nHow often it changes something when no setting is truly better (half a year of monthly decisions, 400 tries)")
for b, t in T.items():
    U = {h: v-v.mean(0) for h, v in t["usd"].items()}; n = len(t["days"]); hit = 0
    for _ in range(400): i = g.integers(0, n, n); hit += bool(walk(t, b, "2026-07-01", U={h: v[i] for h, v in U.items()})[0])
    print(f"  {b:7} {hit/4:.0f}%")
print("\nHow often it finds a setting that truly makes $1 or $2 a day more, within half a year")
for b, t in T.items():
    for extra in (1, 2):
        U = {h: v-v.mean(0)+(extra if h == "Eager" else 0) for h, v in t["usd"].items()}; n = len(t["days"]); hit = 0
        for _ in range(200): i = g.integers(0, n, n); hit += any(c == "Eager" for _, c in walk(t, b, "2026-07-01", U={h: v[i] for h, v in U.items()})[0])
        print(f"  {b:7} ${extra}: {hit/2:.0f}%")
if "save" in sys.argv:
    o = {k: v for k, v in dip.settings(cfg).items() if k != "enabled"}; coach.PAST.write_text(json.dumps({"with": dict(rules=[cfg["main_rule"], cfg["late_rule"]], dip=o, edge=chance.settings(cfg)["min_edge_cents"]), "bots": {b: dict(days=len(t["days"]), bets=t["bets"], usd={h: np.round(v, 2).tolist() for h, v in t["usd"].items()}) for b, t in T.items()}}))
    j = D[D.day >= "2026-06-30"]; np.savez_compressed(coach.BASE, ts=j.ts.values.astype("int32"), z=j.z.values.astype("float32"), left=j.left.values.astype("int8"), mid=j.mid.values.astype("float32"), yes=j.y.values.astype("int8")); print("saved", coach.PAST.stat().st_size, coach.BASE.stat().st_size)

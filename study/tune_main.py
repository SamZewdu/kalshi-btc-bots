"""Round 3 of the search: keep the best bot's shape (main rule) and only turn its own few knobs, all 13,824 ways. Same month-by-month check as study/evolve.py.
   uv run python study/tune_main.py"""
import sys, itertools, json, numpy as np, pandas as pd; sys.path[:0] = ["study"]
from concurrent.futures import ProcessPoolExecutor
from evolve import OUT, BASE, grid, fitness, report, words
KNOBS = dict(hi=[10, 11, 12], lo=[6, 7, 8, 9], zmin=[.75, 1, 1.25, 1.5], cmin=[.2, .5, .65, .75], cmax=[.8, .834, .87, .9, .95, .98], r15min=[None, 0], r60max=[None, 1], r1max=[None, .5, 0])
def setup():
    d = pd.read_parquet(OUT/"table.parquet"); tick, G = grid(d); mon = pd.to_datetime(tick.close_ts, unit="s").dt.strftime("%Y-%m").values; mon[mon == "2026-06"] = "2026-07"; return tick, G, np.repeat(tick.yes.values[:, None], 14, 1), mon
def smooth(F):
    """Half the setting's own score, half the average of the settings one step away, so a lone spike can't win."""
    s, n = np.zeros_like(F), np.zeros_like(F)
    for ax in range(F.ndim):
        for a, b in ((slice(1, None), slice(None, -1)), (slice(None, -1), slice(1, None))):
            i = [slice(None)]*F.ndim; j = list(i); i[ax], j[ax] = a, b; s[tuple(i)] += np.maximum(F[tuple(j)], -2); n[tuple(i)] += 1
    return .5*F+.5*s/n
def job(month):
    tick, G, yes, mon = setup(); tr = mon < month if month != "all" else np.ones(len(tick), bool); te = mon == month; T = {k: v[tr] for k, v in G.items() if k not in "rc"}; days = tick.day[tr].nunique()
    combos = [dict(zip(KNOBS, v)) for v in itertools.product(*KNOBS.values())]; F = np.array([fitness({**BASE, **k}, T, None, yes[tr], mon[tr], days) for k in combos]).reshape([len(v) for v in KNOBS.values()]); S = smooth(F).ravel(); o = np.argsort(-S)
    pick = lambda i: {**BASE, **combos[i]}; out = dict(month=month, smooth=pick(o[0]), sharp=pick(int(F.ravel().argmax())), fit=float(S[o[0]]), top=[words(pick(i)) for i in o[:5]], share_up=float((F > 0).mean()), learned=report(pick(o[0]), G, None, yes, tick, tr))
    if te.any(): out.update({k: report(g, G, None, yes, tick, te) for k, g in (("steady_pick", out["smooth"]), ("best_pick", out["sharp"]), ("main", BASE))})
    return out
if __name__ == "__main__":
    with ProcessPoolExecutor(5) as ex: R = list(ex.map(job, ["2026-09", "2026-10", "2026-11", "2026-12", "all"]))
    (OUT/"tune.json").write_text(json.dumps(R, default=float)); show = lambda r: f"{r['cents']:+.2f}c ({r['lo']:+.1f} to {r['hi']:+.1f}) ${r['usd_day']:+.2f}/day won {r['won']}% n={r['n']}"
    for r in R:
        print(f"\n{r['month']}  {words(r['smooth'])}\n  learned: {show(r['learned'])}")
        if "main" in r: [print(f"  {k:12} {show(r[k])}") for k in ("steady_pick", "best_pick", "main")]
        else: print("\n".join(r["top"]))
    for k in ("steady_pick", "best_pick", "main"): x = [r[k] for r in R if k in r]; print(f"{k:12} {np.average([a['cents'] for a in x], weights=[a['n'] for a in x]):+.2f}c, ${np.mean([a['usd_day'] for a in x]):+.2f} a day")

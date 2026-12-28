"""How each rule does by time of day, Denver time. Current config, after fees. Halves and shuffles show whether a difference is more than luck."""
import sys, pathlib, tempfile, numpy as np, pandas as pd
from common import load, boot, BEST, fee, D
sys.path.insert(0, str(D.parent)); from bot.strategy import load_config, decide
def trades(d, cfg):
    out, seen = [], set()
    for r in d.sort_values("ts").itertuples():
        if r.ticker in seen or round(r.ask-r.bid,4) > cfg["safety"]["max_spread"]: continue
        s, rule, _ = decide(cfg, r.px, r.floor_strike, r.left, r.ask, 1-r.bid)
        if s: seen.add(r.ticker); c = r.ask if s == "up" else 1-r.bid; w = (s == "up") == r.yes; out.append((r.ticker, r.ts, r.day, rule, w, c, w-c-fee(c)))
    return pd.DataFrame(out, columns=["ticker","ts","day","rule","win","cost","pnl"])
den = lambda s: pd.to_datetime(s, unit="s", utc=True).dt.tz_convert("America/Denver")
def show(x, mk, k, width):
    rows = []
    for b in range(0, 24, width):
        y = x[(x.h >= b) & (x.h < b+width)]; m = ((mk.h >= b) & (mk.h < b+width)).sum(); r = dict(start=b, markets=m, trades=len(y), pct=round(100*len(y)/max(m,1)))
        if len(y) > 15: lo, hi = boot(y); r.update(won=round(100*y.win.mean(),1), need=round(100*(y.cost+fee(y.cost)).mean(),1), c=round(100*y.pnl.mean(),2), lo=round(100*lo,1), hi=round(100*hi,1))
        rows.append(r)
    print(f"\n{k}"); print(pd.DataFrame(rows).to_string(index=False)); return pd.DataFrame(rows)
def spread_p(x, width, n=2000):
    """Chance that shuffled times give block averages at least this different."""
    b = (x.h // width).values; p = x.pnl.values; r = np.random.default_rng(1)
    f = lambda b: sum(((p[b == i].mean()-p.mean())**2)*(b == i).sum() for i in np.unique(b)); o = f(b); return np.mean([f(r.permutation(b)) >= o for _ in range(n)])
if __name__ == "__main__":
    cfg = load_config(); pd.set_option("display.width", 200); print("gaps", cfg["main_rule"]["min_gap_dollars"], cfg["late_rule"]["min_gap_dollars"])
    d = load(folder=BEST); d = d[d.day >= "2026-11-05"]
    parts = [pd.read_parquet(f) for f in (D/"long"/"parts").glob("*.parquet")]; old = None
    if parts:
        t = pathlib.Path(tempfile.mkdtemp())
        for f in ("markets","coinbase","bitstamp"): pd.read_parquet(D/"long"/f"{f}.parquet").to_parquet(t/f"{f}.parquet")
        pd.concat(parts).drop_duplicates(["ticker","ts"]).to_parquet(t/"quotes.parquet"); old = load(folder=t); old = old[old.day < "2026-11-05"]
    A = {}
    for nm, z in (("recent, 5 Nov to 27 Dec", d), ("older, 30 Jun to 4 Nov, part of the markets", old)):
        if z is None: continue
        mk = z.drop_duplicates("ticker").copy(); mk["h"] = den(mk.close_ts-900).dt.hour; x = trades(z, cfg); x["h"] = x.ticker.map(mk.set_index("ticker").h)
        print(f"\n===== {nm}: {len(mk)} markets, {mk.day.nunique()} days ====="); A[nm[:5]] = (x, mk)
        show(x, mk, "both rules, 4-hour blocks", 4); show(x[x.rule=="main"], mk, "main", 4); show(x[x.rule=="late"], mk, "late", 4)
        print("chance shuffled times look this different: both %.2f main %.2f late %.2f" % (spread_p(x,4), spread_p(x[x.rule=="main"],4), spread_p(x[x.rule=="late"],4)), "| by hour, both %.2f" % spread_p(x,1))
        mv = z[z.left == 10].copy(); mv["h"] = mv.ticker.map(mk.set_index("ticker").h); print("median gap with 10 min left, by block:", mv.groupby(mv.h//4*4).gap.median().round(0).to_dict())
    H = {k: v[0].groupby("h").pnl.mean() for k, v in A.items()}
    if len(H) == 2: a, b = H.values(); print("\nhourly averages, recent vs older: correlation %.2f" % a.corr(b)); print("best 3 hours recently:", (100*a).round(1).nlargest(3).to_dict(), "-> same hours before:", (100*b[a.nlargest(3).index]).round(1).to_dict())
    x = A["recen"][0]; days = sorted(x.day.unique()); c = days[len(days)//2]; a, b = (x[x.day < c].groupby("h").pnl.mean(), x[x.day >= c].groupby("h").pnl.mean()); print("within recent: first vs second half correlation by hour %.2f" % a.corr(b))
    wk = den(x.ts).dt.dayofweek; print("weekday vs weekend, recent:", {k: (len(y), round(100*y.pnl.mean(),2), [round(100*v,1) for v in boot(y)]) for k, y in (("Mon-Fri", x[wk < 5]), ("Sat-Sun", x[wk >= 5]))})

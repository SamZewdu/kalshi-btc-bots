"""Machine search for a better bot. Thousands of rules compete, the best survive, get mixed and changed, and compete again.
Two learning models (a simple one and a tree one) also guess each market's chance, and rules may use their guesses.

  uv run --with scikit-learn python study/evolve.py walk      search on earlier months, score the winner on the next month. Shows whether the searching itself pays
  uv run --with scikit-learn python study/evolve.py luck      the same search on made-up results where Kalshi's price is exactly fair. Shows how good luck looks
  uv run --with scikit-learn python study/evolve.py final     search on every month from 30 Jun to 27 Dec
The April to June markets in data/older/ are never read here. study/exam.py uses them once."""
import sys, json, time, numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore"); sys.path[:0] = [".", "study"]
from concurrent.futures import ProcessPoolExecutor
import improve, ai_test; from improve import fit; from common import D, fee
OUT = D/"evolve"; STAKE = 10
def prices(folder):
    def f():
        a, b = (pd.read_parquet(folder/f"{k}.parquet").set_index("ts")[k] for k in ("coinbase", "bitstamp")); i = range(int(a.index.min()), int(a.index.max())+60, 60); return a.reindex(i).ffill(limit=2), b.reindex(i).ffill(limit=2)
    return f
def table(folder=D/"long"):
    improve.L = folder; ai_test.prices = prices(folder); return ai_test.table().sort_values(["ticker", "ts"])
FEATS = ["q", "zz", "r1n", "r5n", "r15n", "r60n", "ema", "rsi", "range", "newhi", "busy", "split", "dq"]
def grid(d):
    """One row per market and one column per minute, 14 left down to 1, so a rule is checked everywhere at once."""
    tick = d.drop_duplicates("ticker")[["ticker", "day", "close_ts", "yes"]].reset_index(drop=True); r = d.ticker.map(pd.Series(tick.index, index=tick.ticker)).values; c = 14-d.left.values; G = {}
    for k in FEATS+["bid", "ask", "z", "mid", "spread", "left"]: a = np.full((len(tick), 14), np.nan, np.float32); a[r, c] = d[k].values; G[k] = a
    G["r"], G["c"] = r, c; return tick, G
def tree():
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(learning_rate=.04, max_iter=120, max_leaf_nodes=12, min_samples_leaf=1500, l2_regularization=50, random_state=0)
def X(d): return ai_test.X(d, FEATS)
def learn(A, B, y):
    """Teach both models on some markets. Returns a function that guesses others."""
    w = fit(A, y, ridge=300.); t = tree().fit(B, y); return lambda a, b: (1/(1+np.exp(-a@w)), t.predict_proba(b)[:, 1])
def guesses(d, y, train):
    """Each training market is guessed by models that never saw its stretch of days; the rest by models taught on all training markets."""
    A, B = X(d), d[FEATS+["left"]].values.astype(float); p = np.zeros((2, len(d))); days = np.array(sorted(d.day[train].unique())); block = d.day.map({k: i*5//len(days) for i, k in enumerate(days)}).fillna(-1).values
    for i in range(5): f = learn(A[train & (block != i)], B[train & (block != i)], y[train & (block != i)]); k = train & (block == i); p[:, k] = f(A[k], B[k])
    if (~train).any(): p[:, ~train] = learn(A[train], B[train], y[train])(A[~train], B[~train])
    return p
OFF = None      # what each part of a rule can be. OFF = that part isn't used
GENES = dict(side=["btc", "favourite", "against"], hi=list(range(1, 15)), lo=list(range(1, 15)), cmin=[.2, .3, .4, .5, .55, .6, .65, .7, .75, .8, .85, .9, .95], cmax=[.4, .5, .6, .65, .7, .75, .8, .834, .87, .9, .93, .95, .98, 1.],
    zmin=[OFF, 0, .25, .5, .75, 1, 1.25, 1.5, 2, 2.5, 3], zmax=[OFF, .5, .75, 1, 1.25, 1.5, 2, 2.5, 3], r1min=[OFF, -1, -.5, 0, .5, 1], r1max=[OFF, -1, -.5, 0, .5, 1], r5min=[OFF, -1, -.5, 0, .5, 1], r5max=[OFF, -1, -.5, 0, .5, 1],
    r15min=[OFF, -1, -.5, 0, .5, 1], r15max=[OFF, -1, -.5, 0, .5, 1], r60min=[OFF, -1, -.5, 0, .5, 1], r60max=[OFF, -1, -.5, 0, .5, 1], dip=[OFF, .02, .03, .05, .08, .12], rise=[OFF, .02, .05, .08, .12], calm=[OFF, .7, .85, 1, 1.2], wild=[OFF, .7, .85, 1, 1.2],
    simple=[OFF, 0, .005, .01, .015, .02, .03, .04, .06], trees=[OFF, 0, .005, .01, .015, .02, .03, .04, .06], tight=[OFF, .0101, .0201])
OPT = [k for k, v in GENES.items() if v[0] is OFF]
def allowed(g, G, P=None):
    """Every minute the rule would be happy to buy, the side and the cost."""
    s = np.where(G["z"] > 0, 1, -1) if g["side"] != "favourite" else np.where(G["mid"] > .5, 1, -1); s = -s if g["side"] == "against" else s
    c = np.where(s > 0, G["ask"], 1-G["bid"]); L = G["left"]; ok = (L >= g["lo"]) & (L <= g["hi"]) & (c <= g["cmax"]+1e-6) & (c > 0) & (c < 1)
    ok &= c > g["cmin"]+1e-6      # never at 20 cents or less: a few long shots would decide everything
    for k, v in (("z", G["z"]), ("r1", G["r1n"]), ("r5", G["r5n"]), ("r15", G["r15n"]), ("r60", G["r60n"])):
        if g[k+"min"] is not None: ok &= v*s >= g[k+"min"]
        if g[k+"max"] is not None: ok &= v*s <= g[k+"max"]
    if g["dip"] is not None or g["rise"] is not None:
        m = np.where(s > 0, G["mid"], 1-G["mid"]); up = G["mid"]; hi = np.fmax.accumulate(np.nan_to_num(up, nan=-9), axis=1); lo = np.fmin.accumulate(np.nan_to_num(up, nan=9), axis=1); top = np.where(s > 0, hi, 1-lo); bot = np.where(s > 0, lo, 1-hi)
        if g["dip"] is not None: ok &= top-m >= g["dip"]-1e-6
        if g["rise"] is not None: ok &= m-bot >= g["rise"]-1e-6
    if g["calm"] is not None: ok &= G["busy"]+1 <= g["calm"]
    if g["wild"] is not None: ok &= G["busy"]+1 >= g["wild"]
    if g["tight"] is not None: ok &= G["spread"] <= g["tight"]
    for k in ("simple", "trees"):
        if g[k] is not None: p = P[k]; ok &= np.where(s > 0, p, 1-p)-c-fee(c) >= g[k]
    return ok, s, c
def entries(g, G, P=None):
    """Which minute the rule buys in each market (-1 = never), the side and the cost. A list of rules is a committee: it buys when at least half agree on a side."""
    if isinstance(g, list):
        a = [allowed(x, G, P)[:2] for x in g]; up, dn = (sum((ok & (s == k)).astype(int) for ok, s in a)/len(a) for k in (1, -1)); ok = np.maximum(up, dn) >= .5; s = np.where(up >= dn, 1, -1); c = np.where(s > 0, G["ask"], 1-G["bid"])
    else: ok, s, c = allowed(g, G, P)
    j = np.where(ok.any(1), ok.argmax(1), -1); i = np.arange(len(j)); return j, s[i, j], c[i, j].astype(float)
def nearby(g):
    """Every rule one step away. A rule that only works at exactly one setting is probably luck."""
    out = []
    for k, v in GENES.items():
        i = v.index(g[k])
        for j in {i-1, i+1}:
            if 0 <= j < len(v) and not (g[k] is OFF and v[0] is OFF): out.append(fix({**g, k: v[j]}))
    return out
def score(g, G, P, yes, day, rows):
    """Profit at $10 a bet and how far it is above what fair prices would give, in standard steps."""
    j, s, c = entries(g, {k: v[rows] for k, v in G.items() if k not in "rc"} if rows is not None else G, P if rows is None else {k: v[rows] for k, v in (P or {}).items()}); y = yes if rows is None else yes[rows]; k = j >= 0
    c = c[k]; win = (s[k] > 0) == y[np.arange(len(j)), j][k]; pnl = win-c-fee(c); return k, c, win, pnl
PRICE = .12     # what each extra condition costs a rule, so simple ones win ties
def fitness(g, G, P, yes, mon, days):
    k, c, win, pnl = score(g, G, P, yes, None, None); n = int(k.sum())
    if n < 2.5*days: return -9.      # too few bets to run on its own or to be judged
    usd = STAKE/c*pnl; var = STAKE**2*(1-c)/c; z = usd.sum()/np.sqrt(var.sum()); m = mon[k]; part = [usd[m == q].sum()/np.sqrt(var[m == q].sum()) if (m == q).any() else -1. for q in np.unique(mon)]
    return z+.5*min(part)-PRICE*sum(g[o] is not None for o in OPT)
def new(r):
    g = {k: v[r.integers(len(v))] if v[0] is not OFF else (v[1+r.integers(len(v)-1)] if r.random() < .15 else OFF) for k, v in GENES.items()}; return fix(g)
def fix(g):
    if g["lo"] > g["hi"]: g["lo"], g["hi"] = g["hi"], g["lo"]
    return g
def change(g, r):
    g = dict(g)
    for k in r.choice(list(GENES), 1+r.integers(3), replace=False):
        v = GENES[k]; i = v.index(g[k]); g[k] = OFF if g[k] is not OFF and v[0] is OFF and r.random() < .35 else v[int(np.clip(i+r.integers(-2, 3), 0, len(v)-1))] if r.random() < .7 else v[r.integers(len(v))]
    return fix(g)
def evolve(G, P, yes, mon, days, seed, size=240, rounds=45, steady=False):
    r = np.random.default_rng(seed); seen = {}; key = lambda g: json.dumps(g)
    def f(g):
        k = key(g)
        if k not in seen: seen[k] = fitness(g, G, P, yes, mon, days)
        return seen[k]
    pool = [new(r) for _ in range(size*3)]; path = []
    for n in range(rounds):
        pool = sorted({key(g): g for g in pool}.values(), key=f, reverse=True)[:size//4]; path.append(f(pool[0])); pick = lambda: pool[min(r.integers(len(pool)), r.integers(len(pool)))]; kids = []
        while len(kids) < size:
            a, b = pick(), pick(); kids.append(change(fix({k: (a if r.random() < .5 else b)[k] for k in GENES}) if r.random() < .5 else a, r))
        pool += kids+[new(r) for _ in range(20)]
    pool = sorted({key(g): g for g in pool}.values(), key=f, reverse=True)
    if steady:      # judge the best 60 by themselves and their neighbours together
        calm = lambda g: .5*f(g)+.5*float(np.mean([max(f(x), -2) for x in nearby(g)])); pool = sorted(pool[:60], key=calm, reverse=True); return pool[:30], [calm(g) for g in pool[:30]], path, len(seen)
    return pool[:30], [f(g) for g in pool[:30]], path, len(seen)
def boot(day, x, n=2000):
    g = pd.DataFrame(dict(d=day, x=x)).groupby("d").x.agg(["sum", "count"]).values; r = np.random.default_rng(0); i = r.integers(0, len(g), (n, len(g))); s = g[i].sum(1); return np.percentile(s[:, 0]/s[:, 1], [2.5, 97.5])
def report(g, G, P, yes, tick, rows):
    k, c, win, pnl = score(g, G, P, yes, None, rows); day = tick.day.values[rows][k]; nd = len(np.unique(tick.day.values[rows]))
    if len(c) < 15: return dict(n=len(c))
    lo, hi = boot(day, pnl); usd = STAKE/c*pnl; return dict(n=len(c), per_day=round(len(c)/nd, 1), won=round(100*win.mean(), 1), need=round(100*(c+fee(c)).mean(), 1), mult=round((1/c).mean(), 2), cents=round(100*pnl.mean(), 2), lo=round(100*lo, 1), hi=round(100*hi, 1), usd_day=round(usd.sum()/nd, 2), z=round(usd.sum()/np.sqrt((100*(1-c)/c).sum()), 2))
BASE = {**{k: OFF for k in OPT}, "cmin": .2, "side": "btc", "hi": 11, "lo": 8, "cmax": .833, "zmin": 1}      # today's main rule at Normal
def words(g): return ", ".join(f"{k}={v}" for k, v in g.items() if v is not None)
def committee(top, n=7):
    """The best few rules that differ from each other in at least three settings."""
    out = []
    for g in top:
        if all(sum(g[k] != h[k] for k in GENES) >= 3 for h in out): out.append(g)
        if len(out) == n: break
    return out
def job(a):
    """One full search: teach the models and evolve the rules on the training months only, then score on the test month."""
    global PRICE; month, seed, luck, *more = a; steady = bool(more); PRICE = .4 if steady else .12; t0 = time.time(); d = pd.read_parquet(OUT/"table.parquet"); tick, G = grid(d); yes = np.repeat(tick.yes.values[:, None], 14, 1)
    if luck: yes = np.random.default_rng(1000+seed).random(len(tick))[:, None] < np.nan_to_num(G["mid"])      # exactly fair at every minute: one draw per market, compared with that minute's own price
    mon = pd.to_datetime(tick.close_ts, unit="s").dt.strftime("%Y-%m").values; mon[mon == "2026-06"] = "2026-07"; tr = mon < month if month != "all" else np.ones(len(tick), bool); te = mon == month
    use = tr | te; sel = use[G["r"]]; y = yes[G["r"], G["c"]].astype(float); p = guesses(d[sel], y[sel], tr[G["r"]][sel]); P = {}
    for k, v in zip(("simple", "trees"), p): m = np.full(G["mid"].shape, np.nan, np.float32); m[G["r"][sel], G["c"][sel]] = v; P[k] = m
    T = {k: v[tr] for k, v in G.items() if k not in "rc"}; top, fs, path, tried = evolve(T, {k: v[tr] for k, v in P.items()}, yes[tr], mon[tr], len(np.unique(tick.day[tr])), seed, steady=steady)
    out = dict(month=month, seed=seed, luck=luck, fit=[round(f, 2) for f in fs], path=[round(x, 2) for x in path], tried=tried, top=top, train=report(top[0], G, P, yes, tick, tr), base_train=report(BASE, G, P, yes, tick, tr), base_fit=round(fitness(BASE, T, {k: v[tr] for k, v in P.items()}, yes[tr], mon[tr], 1), 2), secs=round(time.time()-t0))
    if te.any():
        out.update(test=[report(g, G, P, yes, tick, te) for g in top[:10]], base_test=report(BASE, G, P, yes, tick, te)); r = G["r"][sel]; q = te[r]; yy = y[sel][q]; out["miss"] = dict(kalshi=float(((d.mid.values[sel][q]-yy)**2).mean()), simple=float(((p[0][q]-yy)**2).mean()), trees=float(((p[1][q]-yy)**2).mean()))
        out["committee"] = report(committee(top), G, P, yes, tick, te)
        k, c, win, pnl = score(top[0], G, P, yes, None, te); out["bets"] = list(zip(tick.day.values[te][k].tolist(), c.round(3).tolist(), pnl.round(4).tolist()))
    return out
if __name__ == "__main__":
    OUT.mkdir(exist_ok=True); what = sys.argv[1]
    if not (OUT/"table.parquet").exists(): table().to_parquet(OUT/"table.parquet")
    jobs = dict(quick=[("2026-09", 0, False)], steady=[(m, s, False, True) for m in ("2026-09", "2026-10", "2026-11", "2026-12") for s in range(3)], steadyluck=[("all", s, True, True) for s in range(10)], steadyfinal=[("all", s, False, True) for s in range(6)], walk=[(m, s, False) for m in ("2026-09", "2026-10", "2026-11", "2026-12") for s in range(3)], luck=[("all", s, True) for s in range(10)], final=[("all", s, False) for s in range(6)])[what]
    with ProcessPoolExecutor(5) as ex: R = list(ex.map(job, jobs))
    (OUT/f"{what}.json").write_text(json.dumps(R, default=float))
    for r in R:
        print(f"\n{r['month']} seed {r['seed']} luck={r['luck']} tried {r['tried']} in {r['secs']}s  best fit {r['fit'][0]} (main rule {r['base_fit']})\n  {words(r['top'][0])}\n  learned on {r['train']}\n  main there {r['base_train']}")
        if "test" in r: print(f"  NEXT MONTH {r['test'][0]}\n  COMMITTEE {r['committee']}\n  main there {r['base_test']}\n  miss {({k: round(v, 4) for k, v in r['miss'].items()})}")

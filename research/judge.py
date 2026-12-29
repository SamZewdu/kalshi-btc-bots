"""The judge of the research loop. Experiments never change this file, so every idea is scored the same way. See research/program.md.

  uv run --no-sync --with scikit-learn python research/judge.py "what this experiment tries"      score research/experiment.py on Sep to Dec, each month guessed from earlier months only
  ... python research/judge.py --exam NAME      score the kept version once on April to June, which the loop never sees. One look per track
  ... python research/judge.py --last NAME      the same code once more on December to March (needs research/fetch_rest.py to have finished)

An experiment has two tracks:
  predict(train, test)  -> the chance that each test row's market ends Up. Compared with Kalshi's own price
  settings(train, test) -> 1 to buy Up, -1 to buy Down, 0 to wait. The first buy in each market counts, $10 a bet, after fees. Compared with the Solo bot's rule"""
import sys, os, json, time, fcntl, types, warnings, numpy as np, pandas as pd; warnings.filterwarnings("ignore")
for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"): os.environ.setdefault(k, "1")
sys.path[:0] = [".", "study", "research"]
from concurrent.futures import ProcessPoolExecutor
from common import D, fee
OUT = D/"research"; LOG, EXAMS = OUT/"results.tsv", OUT/"exams.json"; MONTHS = ("2026-09", "2026-10", "2026-11", "2026-12"); STAKE, EDGE, WORKERS = 10, .02, 2; FILE = os.environ.get("IDEA", "research/experiment.py")
HIDDEN = ["result", "yes", "y", "win", "pnl", "tr_low_n", "tr_high_n", "bid_n", "ask_n"]      # the answer, and prices from the next minute

def build(folder, to):
    """One row per market per minute left, with everything known at that minute."""
    from evolve import table
    d = table(folder).drop(columns=["t"]); c = pd.read_parquet(folder/"coinbase.parquet").set_index("ts").coinbase; c = c.reindex(range(int(c.index.min()), int(c.index.max())+60, 60)).ffill(limit=2); r = np.log(c).diff()
    m = pd.read_parquet(folder/"markets.parquet").dropna(subset=["floor_strike"]).sort_values("close_ts"); start = m.close_ts-900; off = m.floor_strike-(start.map(c)+(start-60).map(c))/2      # the target is Kalshi's own average price at the open
    m["basis"] = off.rolling(8, min_periods=3).median(); d["basis"] = d.ticker.map(m.set_index("ticker").basis).fillna(0.)      # how far Kalshi's price has been running from Coinbase's lately
    for n in (15, 240, 1440): d[f"vol{n}"] = d.ts.map(r.rolling(n, min_periods=n//2).std())*d.px
    d["month"] = pd.to_datetime(d.close_ts, unit="s").dt.strftime("%Y-%m"); d = d.sort_values(["close_ts", "ts"]).reset_index(drop=True); d.to_parquet(to); return d

def idea():
    m = types.ModuleType("experiment"); exec(compile(open(FILE).read(), FILE, "exec"), m.__dict__); return m

def data(name):
    f = OUT/f"{name}.parquet"; return pd.read_parquet(f) if f.exists() else build(D/{"learn": "long", "exam": "older", "last": "research/oldest"}[name], f)

def solo(d): return np.where((d.left >= 8) & (d.left <= 11) & (d.z.abs() >= 1) & (d.cost < 1/1.2), np.where(d.up, 1, -1), 0)      # the Solo bot's locked rule

def bets(d, side):
    """The first buy in each market."""
    x = d.assign(side=side); x = x[x.side != 0].drop_duplicates("ticker"); c = np.where(x.side > 0, x.ask, 1-x.bid); won = (x.side > 0) == x.yes; per = won-c-fee(c)
    return pd.DataFrame(dict(day=x.day, month=x.month, cost=c, won=won, cents=100*per, usd=STAKE/c*per))

def edge(d, p):
    """What the predictions would earn: buy when the chance beats the cost and fee by 2 cents."""
    u, n = p-d.ask-fee(d.ask), (1-p)-(1-d.bid)-fee(1-d.bid); return np.where(np.maximum(u, n) < EDGE, 0, np.where(u >= n, 1, -1))

def likely(day, x, n=3000):
    """The 95% likely range of an average, drawing whole days."""
    g = pd.DataFrame(dict(d=np.asarray(day), x=np.asarray(x))).groupby("d").x.agg(["sum", "count"]).values; i = np.random.default_rng(0).integers(0, len(g), (n, len(g))); s = g[i].sum(1); return np.percentile(s[:, 0]/s[:, 1], [2.5, 97.5])

def loss(p, y): p = np.clip(p, .002, .998); return -(y*np.log(p)+(1-y)*np.log(1-p))

def one(a, only=None):
    """Teach on `train`, guess `test`, and make sure nothing looked ahead."""
    train, test = a; e = idea()
    see, old = test.drop(columns=HIDDEN), train; out = {}; early = (test.left >= 8).values
    for k in ("predict", "settings"):
        f = getattr(e, k, None)
        if f is None or only not in (None, k): continue
        v = np.asarray(f(old.copy(), see.copy()), float); assert v.shape == (len(test),) and np.isfinite(v).all(), f"{k}: every row needs an answer"
        w = np.asarray(f(old.copy(), see[early].copy()), float); assert np.allclose(v[early], w), f"{k}: an answer changed when later minutes were hidden, so it was looking ahead"
        out[k] = v
    return out

def money(b, days):
    if len(b) < 20: return dict(n=len(b), cents=0., lo=0., hi=0., usd_day=0.)
    lo, hi = likely(b.day, b.cents); return dict(n=len(b), cents=b.cents.mean(), lo=lo, hi=hi, usd_day=b.usd.sum()/days)

def marks(test, got):
    """Score one track or both on the test rows."""
    days = test.day.nunique(); every = sorted(test.day.unique()); R = {}; y = test.y.values
    if "predict" in got:
        p = got["predict"]; g = 1e4*(loss(test.mid.values, y)-loss(p, y)); lo, hi = likely(test.day, g); R["predict"] = dict(score=g.mean(), lo=lo, hi=hi, months={k: float(g[(test.month == k).values].mean()) for k in sorted(test.month.unique())},
            right=100*np.mean((p >= .5) == (y == 1)), kalshi_right=100*np.mean((test.mid.values >= .5) == (y == 1)), money=money(bets(test, edge(test, p)), days))
    if "settings" in got:
        a, b = bets(test, got["settings"]), bets(test, solo(test)); by = lambda x: x.groupby("day").usd.sum().reindex(every, fill_value=0.); u, v = by(a), by(b); se = u.std()/np.sqrt(days); lo, hi = likely(every, (u-v).values)
        R["settings"] = dict(score=u.mean()-se, months={k: float(u[[s.startswith(k) for s in every]].mean()) for k in sorted({s[:7] for s in every})}, money=money(a, days), solo=dict(score=v.mean()-v.std()/np.sqrt(days), **money(b, days)), better=(u-v).mean(), better_lo=lo, better_hi=hi)
    return R

def say(R):
    f = lambda m: f"{m['n']} bets, {m['cents']:+.2f}c a contract ({m['lo']:+.1f} to {m['hi']:+.1f}), ${m['usd_day']:+.2f} a day"; mo = lambda r: " ".join(f"{k[5:]}:{v:+.1f}" for k, v in r["months"].items())
    if "predict" in R: r = R["predict"]; print(f"predict_score:  {r['score']:+.2f}  ({r['lo']:+.1f} to {r['hi']:+.1f}; 0 = Kalshi's price, higher is better)  by month {mo(r)}\n  right {r['right']:.2f}% against Kalshi's {r['kalshi_right']:.2f}%; betting on it: {f(r['money'])}")
    if "settings" in R: r = R["settings"]; print(f"settings_score: {r['score']:+.2f}  (Solo's rule {r['solo']['score']:+.2f}; higher is better)  $ a day by month {mo(r)}\n  {f(r['money'])}\n  Solo's rule: {f(r['solo'])}\n  against Solo ${r['better']:+.2f} a day ({r['better_lo']:+.2f} to {r['better_hi']:+.2f})")

def best(track):
    """The kept score so far, or where the loop starts from."""
    if LOG.exists():
        t = pd.read_csv(LOG, sep="\t"); t = t[t.kept.astype(str).str.contains(track)]
        if len(t): return float(t[f"{track}_score"].iloc[-1])
    return None

def write(R, what, code):
    """Decide what is kept and add it to the log, one experiment at a time."""
    with open(OUT/"lock", "w") as key:
        fcntl.flock(key, fcntl.LOCK_EX); kept = [k for k, r in R.items() if (was := best(k)) is None or r["score"] > was+.001]; new = not LOG.exists(); n = 1 if new else len(pd.read_csv(LOG, sep="\t"))+1
        cell = lambda k, f: f"{f(R[k]):.3f}" if k in R else ""; row = [n, time.strftime("%Y-%m-%d %H:%M"), cell("predict", lambda r: r["score"]), cell("predict", lambda r: r["money"]["cents"]), cell("settings", lambda r: r["score"]), cell("settings", lambda r: r["money"]["cents"]), cell("settings", lambda r: r["money"]["usd_day"]), "+".join(kept) or "no", what.replace("\t", " ")]
        with open(LOG, "a") as f:
            if new: f.write("n\tat\tpredict_score\tpredict_cents\tsettings_score\tsettings_cents\tsettings_usd_day\tkept\twhat\n")
            f.write("\t".join(map(str, row))+"\n")
        (OUT/"versions").mkdir(exist_ok=True); (OUT/"versions"/f"{n:03}.py").write_text(code); return n, kept

def run(what):
    t0 = time.time(); d = data("learn"); parts = [(d[d.month < k], d[d.month == k].reset_index(drop=True)) for k in MONTHS]
    with ProcessPoolExecutor(WORKERS) as ex: got = list(ex.map(one, parts))
    R = marks(pd.concat([b for _, b in parts], ignore_index=True), {k: np.concatenate([g[k] for g in got]) for k in got[0]}); n, kept = write(R, what, open(FILE).read())
    print(f"=== experiment {n}: {what}\n    {'KEPT '+' and '.join(kept) if kept else 'not kept'}, {time.time()-t0:.0f}s"); say(R)

def exam(track, last=False):
    """April to June, scored once with the kept version. `last` is December to March, scored once with exactly the code that sat the first exam."""
    global FILE; done = json.loads(EXAMS.read_text()) if EXAMS.exists() else {}; key = track+(" last" if last else "")
    if key in done: sys.exit(f"The {track} track has had its one look at those markets. More tries there would only find luck.")
    if last: FILE = str(OUT/"versions"/f"exam_{track}.py"); open(FILE, "w").write(done[track]["code"])
    a, b = data("learn"), data("last" if last else "exam"); print(b.ticker.nunique(), "markets", b.day.min(), b.day.max()); got = one((a, b), track); R = marks(b, got); say(R); done[key] = dict(at=time.strftime("%Y-%m-%d %H:%M"), result=R[track], code=open(FILE).read()); EXAMS.write_text(json.dumps(done, default=float, indent=1))

if __name__ == "__main__":
    os.nice(15); OUT.mkdir(exist_ok=True)
    if sys.argv[1] in ("--exam", "--last"): exam(sys.argv[2], sys.argv[1] == "--last")
    else: run(sys.argv[1])

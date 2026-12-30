"""The wider signal search, 29 Dec 2026: 28 families of ideas, fixed before any result was seen. Changes no bot.

  uv run --no-sync --offline --with scikit-learn python research/wider.py btc       1. does it call Bitcoin at all? Taught on 2024 to 8 Dec 2025, tested on the year after
  ... python research/wider.py kalshi    2. does it add to Kalshi's price? Each month from April guessed from earlier months only
  ... python research/wider.py luck      3. the same search with signals taken from other weeks, which can only win by luck

Needs research/fetch_signals.py and then research/signals.py."""
import os, sys, json, time; sys.path[:0] = [".", "study", "research"]
import judge, numpy as np, pandas as pd; from judge import data, likely, loss, bets, edge, solo, D
from signals import FAMILIES, S
from concurrent.futures import ThreadPoolExecutor
CUT = 1765238400; E = judge.idea(); BASE = ["q", "qq", "bz", "bs", "split"]; MONTHS = [f"2026-{m:02}" for m in range(4, 13)]; WORKERS = 4
OWN = {"Kalshi's own crowd: volume and price runs": ["dq1", "dq5", "dqvol"], "Settlement averages the last 60 seconds": ["late1", "late2", "lateq"], "Coinbase against Binance": ["cbgap", "cbgap5"]}      # only exist where Kalshi's or Coinbase's prices do
ALL = list(dict.fromkeys(k for v in FAMILIES.values() for k in v))

def fit(A, y, start, hold, w=None):
    """Logistic regression from a starting guess; every number has to earn its say against `hold`."""
    m, s = A.mean(0), A.std(0); s[s == 0] = 1; B = np.column_stack([np.ones(len(A)), (A-m)/s]); w = np.zeros(B.shape[1]); H = hold*np.eye(len(w)); H[0, 0] = 1
    for _ in range(8): p = 1/(1+np.exp(-np.clip(start+B@w, -30, 30))); w += np.linalg.solve(B.T@(B*(p*(1-p))[:, None])+H, B.T@(y-p)-H@w)
    return lambda A, start: start+np.column_stack([np.ones(len(A)), (A-m)/s])@w

def made(lefts=(14, 12, 10, 7, 4, 2)):
    """Pretend 15-minute markets from Binance's prices: the target and the final price are the middles of their last minutes, close to how Kalshi averages 60 seconds."""
    F = pd.read_parquet(S/"signals.parquet"); mid = (F.p+F.open)/2; out = []
    for l in lefts:
        d = F[(F.index+60*l) % 900 == 0]; end = d.index+60*l; d = d.assign(left=l, target=mid.reindex(end-900).values, final=mid.reindex(end).values, end=end); out.append(d)
    d = pd.concat(out).dropna(subset=["target", "final", "x_dvolday", "vr15", "cross5", "fundz"]); d["y"] = (d.final >= d.target)*1.; d["zz"] = ((d.p-d.target)/(d.s*np.sqrt(d.left-2/3))).clip(-6, 6); d["day"] = d.end//86400; return d

def cols(d, names, q):
    """Each number alone and with the time left; the x_ ones scale how sure the starting guess is."""
    t = ((d.left.values-7)/7).astype(float); out = []
    for k in names:
        v = np.nan_to_num(d[k].values.astype(float)); v = v*np.clip(q, -4, 4) if k.startswith("x_") else v; out += [v] if k[0] == "h" and k[1:].isdigit() else [v, v*t]
    return np.column_stack(out)

def begin(d):
    z = d.zz.values; t = (d.left.values-7)/7; return np.column_stack([z, z*t, z*np.abs(z), z*np.log(d.s.values/d.p.values*2000), z*z*z/20])

def one_btc(n):
    names = ALL if n == "Everything together" else FAMILIES[n]; tr, te = G; k = tr.twin.notna().values if "twin" in names else np.ones(len(tr), bool); f = fit(cols(tr[k], names, BTR[k]), tr.y.values[k], BTR[k], 1000. if n == "Everything together" else 300.); p = f(cols(te, names, BTE), BTE); return n, p

def btc():
    global G, BTR, BTE; d = made(); tr, te = d[d.end < CUT], d[d.end >= CUT]; b = fit(begin(tr), tr.y.values, 0., 10.); BTR, BTE = b(begin(tr), 0.), b(begin(te), 0.); G = (tr, te); y = te.y.values; sg = lambda v: 1/(1+np.exp(-v)); print(len(tr), "rows to learn from,", len(te), "to test on. Distance alone is right", f"{100*np.mean((BTE > 0) == (y > 0)):.2f}%")
    res = {}
    with ThreadPoolExecutor(WORKERS) as ex:
        for n, p in ex.map(one_btc, [*FAMILIES, "Everything together"]): res[n] = p
    from sklearn.ensemble import HistGradientBoostingClassifier as H
    X = lambda d, q: np.column_stack([q, d.left.values, d.zz.values, d[ALL].values]); k = tr.twin.notna().values; m = H(learning_rate=.03, max_iter=150, max_leaf_nodes=16, min_samples_leaf=3000, l2_regularization=100, random_state=0).fit(X(tr, BTR), tr.y.values); q = np.clip(m.predict_proba(X(te, BTE))[:, 1], .002, .998); res["Trees on everything"] = np.log(q/(1-q))
    print("gain in score on Bitcoin itself, against distance and jumpiness alone"); first = (te.left == 14).values
    for n, p in sorted(res.items(), key=lambda x: -np.mean(loss(sg(BTE), y)-loss(sg(x[1]), y))): g = 1e4*(loss(sg(BTE), y)-loss(sg(p), y)); lo, hi = likely(te.day, g); h = likely(te.day[first], g[first]); print(f"  {n:46} {g.mean():+6.2f} ({lo:+.1f} to {hi:+.1f})   at 14 minutes left {g[first].mean():+6.2f} ({h[0]:+.1f} to {h[1]:+.1f}), right {100*np.mean((p[first] > 0) == (y[first] > 0)):.2f}%")
    print(f"  distance alone at 14 minutes left: right {100*np.mean((BTE[first] > 0) == (y[first] > 0)):.2f}%"); keep = {n: p-BTE for n, p in res.items()}      # how far each family pushes the guess
    pd.DataFrame(keep, index=pd.MultiIndex.from_arrays([te.end, te.left], names=["end", "left"])).to_parquet(S/"push.parquet")

def kalshi_rows(shift=0):
    parts = {"last": "research/oldest", "exam": "older", "learn": "long"}; F = pd.read_parquet(S/"signals.parquet"); F = F[F.index >= 1765000000-shift].copy(); px = F[["p", "s"]].copy(); F.index = F.index+shift; al = []
    for k, folder in parts.items():
        raw = data(k); d = E.more(raw); d["day"] = raw.day; d = d[d.ts.isin(F.index)].join(F[ALL].rename(columns=lambda c: c if c not in d.columns else c), on="ts", rsuffix="_new") if not set(ALL) & set(d.columns) else d.drop(columns=list(set(ALL) & set(d.columns))).join(F[ALL], on="ts")
        c = pd.read_parquet(D/folder/"coinbase.parquet").set_index("ts").coinbase; g = c-px.p.reindex(c.index); g = g/px.s.reindex(c.index); g = pd.DataFrame(dict(cbgap=(g-g.rolling(60, min_periods=30).median()), cbgap5=g-g.shift(5))).clip(-5, 5); d = d.join(g, on="ts"); al.append(d)
    d = pd.concat(al, ignore_index=True).drop_duplicates(["ticker", "left"]).sort_values(["close_ts", "ts"]).reset_index(drop=True); d = d[d.fund.notna()].reset_index(drop=True); g = d.groupby("ticker"); d["dq1"] = (d.q-g.q.shift(1)).fillna(0).clip(-3, 3); d["dq5"] = (d.q-g.q.shift(5)).fillna(0).clip(-4, 4);
    d["dqvol"] = d.dq1*(d.spread < .015); d["late1"] = d.bz*(d.left == 1); d["late2"] = d.bz*(d.left == 2); d["lateq"] = d.q*(d.left <= 2); return d

def lay(d, extra=None):
    """All numbers in one light table, scaled by their spread before April, plus where each idea's columns are."""
    q = d.q.values; names = BASE+[k for v in groups().values() for k in v]; names = list(dict.fromkeys(names)); early = d.month.values < MONTHS[0]; X, at = [np.ones(len(d), "float32"), ((d.left.values-7)/7).astype("float32")], {}
    for k in names: c = cols(d, [k], q); at[k] = list(range(len(X), len(X)+c.shape[1])); X += [v.astype("float32") for v in c.T]
    for k, v in (extra or {}).items(): at[k] = [len(X), len(X)+1]; X += [v.astype("float32"), (v*(d.left.values-7)/7).astype("float32")]
    X = np.column_stack(X); sd = X[early].std(0); sd[sd == 0] = 1; sd[0] = 1; X /= sd; return X, at
def walk(d, X, at, names, hold=300.):
    """Every month from April guessed from all earlier months, a slice of rows at a time to stay light."""
    c = [0, 1]+[j for k in dict.fromkeys(BASE+list(names)) for j in at[k]]; q, y, mo = d.q.values, d.yes.values.astype(float), d.month.values; p = np.full(len(d), np.nan); w = np.zeros(len(c)); H0 = hold*np.eye(len(c)); H0[0, 0] = 1
    for m in MONTHS:
        n = np.searchsorted(mo, m); e = np.searchsorted(mo, m, side="right")      # rows are in time order
        for _ in range(8 if m == MONTHS[0] else 3):
            H, g = H0.copy(), -H0@w
            for i in range(0, n, 40000): B = X[i:min(i+40000, n)][:, c].astype(float); s = slice(i, min(i+40000, n)); r = 1/(1+np.exp(-np.clip(q[s]+B@w, -30, 30))); H += B.T@(B*(r*(1-r))[:, None]); g += B.T@(y[s]-r)
            w = w+np.linalg.solve(H, g)
        p[n:e] = q[n:e]+X[n:e][:, c].astype(float)@w
    return 1/(1+np.exp(-p[mo >= MONTHS[0]]))
def groups(): return {**FAMILIES, **OWN}
def gain(d, p0, p): return 1e4*(loss(p0, d.y.values)-loss(p, d.y.values))

def run_all(d, extra=None, workers=2):
    X, at = lay(d, extra); g = groups(); jobs = [("base", [], 300.), *[(n, v, 300.) for n, v in g.items()], ("Everything together", list(dict.fromkeys(k for v in g.values() for k in v)), 3000.), *[(k, [k], 300.) for k in extra or {}]]
    with ThreadPoolExecutor(workers) as ex: return dict(ex.map(lambda j: (j[0], walk(d, X, at, j[1], j[2])), jobs))

def kalshi():
    d = kalshi_rows(); t = d[d.month >= MONTHS[0]].reset_index(drop=True); print(d.ticker.nunique(), "markets,", t.ticker.nunique(), "tested, April to December 2026"); X2 = {}; y = t.y.values
    U = pd.read_parquet(S/"push.parquet"); L = np.array([14, 12, 10, 7, 4, 2]); near = L[np.abs(d.left.values[:, None]-L).argmin(1)]; ix = pd.MultiIndex.from_arrays([d.close_ts.astype(int), near])      # taught on 2024 and 2025, before these markets
    for n in ("Everything together", "Trees on everything"):
        v = np.nan_to_num(U[n].reindex(ix).values); v[near < d.left.values] = 0      # never a push from a later minute than the row's own
        X2[n+", taught on 2024 and 2025"] = v
    del U; P = run_all(d, X2)
    good = {n: gain(t, P["base"], P[n]).mean() for n in P if n != "base"}; recent = (t.month >= "2026-09").values; b = 1e4*(loss(t.mid.values, y)-loss(P["base"], y)); lo, hi = likely(t.day, b); print(f"the Prediction bot's numbers alone, against Kalshi's price: {b.mean():+.2f} ({lo:+.1f} to {hi:+.1f})")
    print("gain on top of that | since September | betting on it, cents a contract after fees"); out = []
    for n in sorted(good, key=lambda n: -good[n])+["base"]:
        g = gain(t, P["base"], P[n]); lo, hi = likely(t.day, g); m = bets(t, edge(t, P[n])); r = m[m.month >= "2026-09"]; a, z = likely(m.day, m.cents); print(f"  {n:58} {g.mean():+.2f} ({lo:+.1f} to {hi:+.1f}) | {g[recent].mean():+.2f} | {len(m):4} bets {m.cents.mean():+.2f} ({a:+.1f} to {z:+.1f}), since Sep {len(r)} {r.cents.mean():+.2f}"); out.append([n, g.mean(), lo, hi, g[recent].mean(), len(m), m.cents.mean(), a, z])
    s = bets(t, solo(t)); a, z = likely(s.day, s.cents); print(f"  the Solo bot's rule on the same markets: {len(s)} bets {s.cents.mean():+.2f} ({a:+.1f} to {z:+.1f}), since Sep {s[s.month >= '2026-09'].cents.mean():+.2f}")
    pd.DataFrame(out, columns=["idea", "gain", "lo", "hi", "recent", "bets", "cents", "clo", "chi"]).to_csv(judge.OUT/"wider.tsv", sep="\t", index=False); pd.DataFrame(P).assign(ticker=t.ticker, left=t.left).to_parquet(S/"kalshi_guesses.parquet")

def luck(n=10):
    """The same search with every outside signal taken from other weeks and hours: whatever scores best there is luck."""
    rows = []
    for i in range(1, n+1):
        d = kalshi_rows(shift=(i*17*24+7)*3600); d["dqvol"] = 0.; t = d[d.month >= MONTHS[0]].reset_index(drop=True); P = run_all(d); g = {k: gain(t, P["base"], P[k]).mean() for k in P if k != "base" and k not in OWN}; k = max(g, key=g.get); m = {j: bets(t, edge(t, P[j])).cents for j in g}; c = max(m, key=lambda j: m[j].mean()); rows.append([i, k, g[k], g["Everything together"], c, m[c].mean(), len(m[c])]); print(f"  other weeks {i}: best gain {g[k]:+.2f} ({k}), everything together {g['Everything together']:+.2f}; best betting {m[c].mean():+.2f}c over {len(m[c])} ({c})", flush=True)

if __name__ == "__main__":
    os.nice(15); t0 = time.time(); globals()[sys.argv[1]](); print(f"{time.time()-t0:.0f}s")

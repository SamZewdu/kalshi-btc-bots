"""Do RSI and MACD add anything to Kalshi's own price? The list of versions was fixed before any result was seen. Changes no bot.

  uv run --no-sync --offline --with scikit-learn python study/momentum.py

Standard settings, on 1-minute and 5-minute prices: RSI 14 (Wilder's average) and MACD 12, 26, 9.
Three stretches: Sep to Dec 2026 (each month guessed from earlier months), then Apr to Jun 2026 and 15 Dec 2025 to Mar 2026 (taught on Jun 30 to Dec 27). All three were used by earlier studies, so a good result is a lead and not proof."""
import os, sys; sys.path[:0] = [".", "study", "research"]
import judge, numpy as np, pandas as pd; from judge import data, likely, loss, bets, edge, MONTHS, D
from common import fee
from concurrent.futures import ProcessPoolExecutor
E = judge.idea(); BASES = {"Kalshi's price": ["q"], "Prediction bot": ["q", "qq", "bz", "bs", "split"]}
IDEAS = {"RSI 1m": ["rsi1"], "RSI 5m": ["rsi5"], "RSI above 70 or below 30, 1m": ["hot1"], "RSI above 70 or below 30, 5m": ["hot5"], "MACD 1m": ["macd1", "hist1"], "MACD 5m": ["macd5", "hist5"],
         "RSI and MACD, 1m and 5m": ["rsi1", "rsi5", "hot1", "hot5", "macd1", "hist1", "macd5", "hist5"]}
IDEAS["Same, from 7 days earlier (should be useless)"] = ["old_"+k for k in IDEAS["RSI and MACD, 1m and 5m"]]
FOLDER = {"learn": "long", "exam": "older", "last": "research/oldest"}

def signs(folder):
    """RSI and MACD at the end of every minute, from prices up to that minute only."""
    c = pd.read_parquet(D/folder/"coinbase.parquet").set_index("ts").coinbase; c = c.reindex(range(int(c.index.min()), int(c.index.max())+60, 60)).ffill(limit=2); out = pd.DataFrame(index=c.index)
    for m in (1, 5):
        p = c[c.index % (60*m) == 0]; ch = p.diff(); w = lambda x: x.ewm(alpha=1/14, min_periods=14).mean(); up, dn = w(ch.clip(lower=0)), w(-ch.clip(upper=0)); rsi = 100*up/(up+dn); size = ch.rolling(60).std()
        e = lambda x, n: x.ewm(span=n, min_periods=n).mean(); macd = e(p, 12)-e(p, 26); hist = macd-e(macd, 9)
        f = pd.DataFrame({f"rsi{m}": (rsi-50)/20, f"hot{m}": (rsi > 70)*1.-(rsi < 30)*1., f"macd{m}": (macd/size).clip(-5, 5), f"hist{m}": (hist/size).clip(-5, 5)}); f[f"hot{m}"] = f[f"hot{m}"].where(rsi.notna()); out = out.join(f.reindex(c.index).ffill(limit=m-1) if m > 1 else f)
    return out.join(out.shift(7*1440).add_prefix("old_")).assign(now=c, later=c.shift(-15))

def load(name): s = signs(FOLDER[name]); d = data(name); return d.join(s, on="ts"), s

def guess(a):
    train, test, names = a; return E.logit(train, test, names)

def stats(d, p0, p1):
    y = d.y.values; g = 1e4*(loss(p0, y)-loss(p1, y)); return g.mean(), *likely(d.day, g)

if __name__ == "__main__":
    os.nice(15); L = {k: load(k) for k in FOLDER}; learn = L["learn"][0]
    print("missing values:", {k: round(float(v[0][IDEAS["RSI and MACD, 1m and 5m"]].isna().mean().max()), 4) for k, v in L.items()})
    print("\nA. BTC itself: does the sign call the next 15 minutes? 50% = coin flip. Every 15 minutes, no overlap")
    A = pd.concat([s[s.index % 900 == 0].dropna(subset=["later", "now", "rsi5", "macd5"]).assign(part=k) for k, (_, s) in L.items()]); A = A[A.later != A.now]; A["day"] = A.index//86400; A["day"] = A.part+A.day.astype(str); rose = np.where(A.later > A.now, 1, -1)
    for n, v in (("RSI above 50 = up, 1m", A.rsi1), ("RSI above 50 = up, 5m", A.rsi5), ("RSI over 70 = down, under 30 = up, 1m", -A.hot1), ("RSI over 70 = down, under 30 = up, 5m", -A.hot5), ("MACD above its signal line = up, 1m", A.hist1), ("MACD above its signal line = up, 5m", A.hist5), ("MACD above 0 = up, 1m", A.macd1), ("MACD above 0 = up, 5m", A.macd5)):
        k = (v != 0).values; hit = 100.*(np.sign(v.values[k]) == rose[k]); lo, hi = likely(A.day[k], hit); print(f"  {n:42} right {hit.mean():.2f}% ({lo:.1f} to {hi:.1f}) of {k.sum()}", {p: round(hit[(A.part[k] == p).values].mean(), 1) for p in L})
    walk = [(learn[learn.month < m], learn[learn.month == m]) for m in MONTHS]; sets = {"Sep-Dec 26": walk, "Apr-Jun 26": [(learn, L["exam"][0])], "Dec 25-Mar 26": [(learn, L["last"][0])]}
    # the 7-days-earlier check has no values in the first week of a stretch: they count as 0 for both training and testing, like any missing value
    jobs = {(s, b, n): [(tr, te, base+x) for tr, te in parts] for s, parts in sets.items() for b, base in BASES.items() for n, x in {"-": [], **IDEAS}.items()}
    flat = [(k, i) for k, v in jobs.items() for i in range(len(v))]
    with ProcessPoolExecutor(3) as ex: got = list(ex.map(guess, [jobs[k][i] for k, i in flat], chunksize=4))
    P = {}; [P.setdefault(k, []).append(g) for (k, i), g in zip(flat, got)]; P = {k: np.concatenate(v) for k, v in P.items()}; T = {s: pd.concat([te for _, te in parts], ignore_index=True) for s, parts in sets.items()}; rows = []
    print("\nB. Added to the predictions: gain in score (0 = adds nothing, higher is better), with the 95% likely range")
    for b in BASES:
        print(" on top of", b, "| its own score against Kalshi's price:", {s: round(1e4*float(np.mean(loss(T[s].mid.values, T[s].y.values)-loss(P[s, b, "-"], T[s].y.values))), 2) for s in sets})
        for n in IDEAS:
            cells = [stats(T[s], P[s, b, "-"], P[s, b, n]) for s in sets]; al = stats(pd.concat([T[s].assign(day=s+T[s].day) for s in sets]), np.concatenate([P[s, b, "-"] for s in sets]), np.concatenate([P[s, b, n] for s in sets]))
            print(f"  {n:46}", " | ".join(f"{c[0]:+.2f} ({c[1]:+.1f} to {c[2]:+.1f})" for c in cells+[al])); rows.append([b, n, *cells, al])
    print("\nC. Betting on it (buy when the chance beats cost and fee by 2 cents), cents a contract after fees")
    for b in BASES:
        for n in ["-", *IDEAS]:
            x = [bets(T[s], edge(T[s], P[s, b, n])).assign(part=s) for s in sets]; al = pd.concat(x); al["day"] = al.part+al.day; lo, hi = likely(al.day, al.cents) if len(al) > 20 else (0, 0); print(f"  {b:15} {n:46}", " | ".join(f"{len(v):4} {v.cents.mean():+.2f}" for v in x), f"| all {len(al)} {al.cents.mean():+.2f} ({lo:+.1f} to {hi:+.1f})")
    print("\nD. The usual chart rules as bets: first look in each market where the rule speaks, 14 to 1 minutes left, 20 to 95 cents")
    al = pd.concat([v[0].assign(day=k+v[0].day) for k, v in L.items()], ignore_index=True).sort_values(["close_ts", "ts"])
    for n, v in (("RSI over 70 buy Down, under 30 buy Up, 1m", -al.hot1), ("Same, 5m", -al.hot5), ("RSI over 70 buy Up, under 30 buy Down, 1m", al.hot1), ("Same, 5m", al.hot5), ("MACD above its signal line buy Up, 1m", al.hist1), ("Same, 5m", al.hist5)):
        side = np.sign(v.fillna(0).values); c = np.where(side > 0, al.ask, 1-al.bid); side = np.where((c > .2) & (c < .95), side, 0); b = bets(al, side); lo, hi = likely(b.day, b.cents); print(f"  {n:44} {len(b):6} bets {b.cents.mean():+.2f}c ({lo:+.1f} to {hi:+.1f})", {k: round(b.cents[b.day.str.startswith(k)].mean(), 2) for k in L})

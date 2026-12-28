"""Checks behind the "New rule ideas" note. Every past market here has been used before, so nothing below is proof: it only says which ideas are worth new pretend trades."""
import sys, csv, copy, numpy as np, pandas as pd, warnings, requests, time
sys.path.insert(0, ".."); from common import D, load, boot, fee, BEST
from bot.strategy import load_config, decide
from bot import ledger, limit
warnings.filterwarnings("ignore"); cfg = load_config(); rng = np.random.default_rng(1)
def line(n, y):
    if len(y) < 20: print(f"  {n:46s} n={len(y)}"); return
    lo, hi = boot(y); print(f"  {n:46s} n={len(y):5d} won {y.win.mean():6.1%} needed {(y.cost+fee(y.cost)).mean():6.1%}  {100*y.pnl.mean():+.2f} ({100*lo:+.1f} to {100*hi:+.1f})")

print("1. PRETEND TRADES"); T = [t for t in ledger.read() if t["result"]]
for nm in ("all","main","late"):
    x = [t for t in T if nm in ("all", t["rule"])]; c = np.array([float(t["cost"]) for t in x]); n = np.array([float(t["contracts"]) for t in x]); p = np.array([float(t["pnl"]) for t in x]); w = sum(t["result"]=="won" for t in x)
    s = rng.random((200000, len(x))) < c; sim = (s*n-n*c-n*fee(c)).sum(1)
    print(f"  {nm}: {len(x)} trades, won {w}, profit {p.sum():+.2f}; if Kalshi's prices were exactly fair: average {sim.mean():+.2f}, this good or better {np.mean(sim >= p.sum()-1e-9):.0%} of the time; up side {sum(t['side']=='up' for t in x)}")
L = [r for r in ledger.read(limit.CSV) if r["result"]]; print(f"  limit test: {len(L)} signals, filled {sum(float(r['filled'])>0 for r in L)}, buy now {sum(float(r['now_pnl']) for r in L):+.2f}, limit {sum(float(r['limit_pnl']) for r in L):+.2f}")

print("\n2. WHICH PRICE MATCHES KALSHI'S FINAL NUMBER (12-hour recording)")
R = [r for r in csv.reader(open(D/"live.csv")) if len(r) > 3 and r[2] not in ("error","none")]
S = {n: pd.Series({float(r[1]): float(r[2]) for r in R if r[0] == n}).sort_index() for n in ("robinhood","coinbase")}
k = pd.DataFrame([(float(r[1]), r[2], float(r[4]), float(r[5]), float(r[6])) for r in R if r[0] == "kalshi"], columns=["t","tk","close","bid","ask"]); mk = {}
for tk, cl in k.groupby("tk").close.first().items():
    m = requests.get(f"https://api.elections.kalshi.com/trade-api/v2/markets/{tk}", timeout=20).json()["market"]; time.sleep(.3)
    if m.get("result") in ("yes","no"): mk[tk] = (cl, float(m["floor_strike"]), float(str(m["expiration_value"]).replace(",","")), m["result"] == "yes")
E = pd.DataFrame([[S[n][cl-60:cl].mean()-v for n in S] for cl, _, v, _ in mk.values()], columns=list(S)).dropna()
for n in S: print(f"  {n}: average {E[n].mean():+.2f} from Kalshi's final price, middle half {E[n].quantile(.25):+.1f} to {E[n].quantile(.75):+.1f}, typical miss {E[n].abs().mean():.2f}, miss after removing the average {(E[n]-E[n].mean()).abs().mean():.2f}  ({len(E)} markets)")

import json; (D/"report").mkdir(exist_ok=True); (D/"report"/"price_check.json").write_text(json.dumps([dict(close=pd.Timestamp(v[0], unit="s", tz="UTC").isoformat(), robinhood=round(a, 2), coinbase=round(b, 2)) for v, (a, b) in zip(mk.values(), E.values)]))
print("\n3. SAME SETTINGS, SAME NIGHT, DIFFERENT PRICE (recording, one look a second, top of the book)")
def candles(lo, hi):
    out = []
    while lo < hi:
        j = requests.get("https://api.exchange.coinbase.com/products/BTC-USD/candles", params=dict(granularity=60, start=int(lo), end=int(min(hi, lo+290*60))), timeout=20).json(); out += [(x[0]+60, float(x[4])) for x in j]; lo += 290*60; time.sleep(.3)
    return pd.Series(dict(out)).sort_index()
C = candles(k.t.min()-7200, k.t.max()+60); V = np.log(C).diff().rolling(60).std()*C
at = lambda s, t: s.values[np.clip(np.searchsorted(s.index.values, t, "right")-1, 0, None)]
k["vol"] = at(V, k.t.values); off = E.robinhood.mean()
for nm, px in (("Robinhood as it is", at(S["robinhood"], k.t.values)), (f"Robinhood minus ${off:.1f}", at(S["robinhood"], k.t.values)-off), ("Coinbase", at(S["coinbase"], k.t.values))):
    out, seen = [], set()
    for r, p in zip(k.itertuples(), px):
        if r.tk in seen or r.tk not in mk or r.ask-r.bid > .0301: continue
        side, rule, _ = decide(cfg, p, mk[r.tk][1], (r.close-r.t)/60, r.ask, 1-r.bid, r.vol)
        if side: seen.add(r.tk); c = r.ask if side == "up" else 1-r.bid; w = (side == "up") == mk[r.tk][3]; out.append((r.tk[-8:], rule, side, w, round(c,3), 10/c*(w-c-fee(c))))
    print(f"  {nm:24s} {len(out)} trades, up {sum(o[2]=='up' for o in out)}, won {sum(o[3] for o in out)}, {sum(o[5] for o in out):+.2f}"); print("     ", " ".join(f"{o[0]}{o[2][0]}{'+' if o[3] else '-'}" for o in out))

d = load(folder=BEST); d = d[(d.ask-d.bid).round(4) <= .03].sort_values(["ticker","ts"]); print(f"\nPAST PRICES: {d.ticker.nunique()} markets, {d.day.min()} to {d.day.max()} (all used before)")
d["z"] = d.gap/(d.vol*np.sqrt(d.left)); first = lambda x: x.drop_duplicates("ticker")
main = d.left.between(8,11)&(d.mult > 1.2); late = d.left.between(1,5)&(d.mult <= 1.2)
print("4. HOW BIG THE GAP IS, main rule window. A real edge should grow with the gap"); 
m0 = first(d[main&(d.z >= 1)])
G = []
for a, b in ((0,.5),(.5,1),(1,1.25),(1.25,1.5),(1.5,2),(2,9)):
    y = first(d[main&(d.z >= a)&(d.z < b)]); line(f"entry gap {a} to {b} normal moves", y)
    if len(y) > 20: lo, hi = boot(y); G.append(dict(gap=f"{a:g} to {b:g}", trades=len(y), cents=round(100*y.pnl.mean(), 2), low=round(100*lo, 1), high=round(100*hi, 1)))
(D/"report"/"gap_size.json").write_text(json.dumps(G))
for a in (.75,1,1.25,1.5,2): line(f"at least {a} normal moves", first(d[main&(d.z >= a)]))
print("5. MAIN RULE (1 normal move) SPLIT"); 
for s in (True, False): line("up" if s else "down", m0[m0.up == s])
for a, b in ((0,.5),(.5,.65),(.65,.75),(.75,.834)): line(f"price {a} to {b}", m0[(m0.cost > a)&(m0.cost <= b)])
print("6. LATE RULE ($300 and 1 normal move) BY PRICE"); l0 = first(d[late&(d.gap >= 300)&(d.z >= 1)]); line("all", l0)
for a, b in ((0,.95),(.95,.98),(.98,.99),(.99,.995),(.995,1)): line(f"price {a} to {b}", l0[(l0.cost > a)&(l0.cost <= b)])
for a in (.98,.99,.995): line(f"only enter at {a} or cheaper", first(d[late&(d.gap >= 300)&(d.z >= 1)&(d.cost <= a+1e-9)]))
print("7. IF THE PRICE FED IN RUNS HIGH, main rule")
for o in (0, 5, 8, 12):
    x = d.copy(); x["delta"] = x.delta+o; x["up"] = x.delta > 0; x["cost"] = np.where(x.up, x.ask, 1-x.bid); x["mult"] = 1/x.cost; x["win"] = x.up == x.yes; x["pnl"] = x.win-x.cost-fee(x.cost); x = x[(x.cost > 0)&(x.cost < 1)]
    y = first(x[x.left.between(8,11)&(x.mult > 1.2)&(x.delta.abs()/(x.vol*np.sqrt(x.left)) >= 1)]); line(f"price ${o} too high (up {y.up.mean():.0%})", y)
print("8. BY HOW MUCH BTC WAS MOVING, main rule"); q = m0.vol/m0.px*1e4; e = q.quantile([0,.25,.5,.75,1]).values
for i, nm in enumerate(("calmest quarter","second","third","wildest quarter")): line(nm, m0[(q >= e[i])&(q <= e[i+1])])
print("9. LATE RULE PRICE CAP, by period (searched half of older months, untouched half, recent months)")
used = set(pd.read_parquet(BEST/"search"/"table.parquet", columns=["ticker"]).ticker); L1 = d[late&(d.gap >= 300)&(d.z >= 1)]
for cap in (.95, .97, .98, .985, .99, 1):
    x = first(L1[L1.cost <= cap+1e-9]); per = {"older, searched": (x.day < "2026-11-05")&x.ticker.isin(used), "older, untouched": (x.day < "2026-11-05")&~x.ticker.isin(used), "recent": x.day >= "2026-11-05"}
    print(f"  cap {cap}: {len(x)} trades, {(~x.win).sum()} lost, {100*x.pnl.mean():+.2f}, ${(10/x.cost*x.pnl).sum():+.0f} at $10 | " + " | ".join(f"{n}: {k.sum()} trades, {(~x.win[k]).sum()} lost, {100*x.pnl[k].mean():+.2f}" for n, k in per.items()))
x = first(L1[L1.cost <= .98+1e-9]); n = len(x); print(f"  at 98 cents: {n} trades with no loss still allows a true loss rate up to {1-.05**(1/n):.1%}; break-even loss rate {1-(x.cost+fee(x.cost)).mean():.1%}; {n/d.day.nunique():.1f} a day; bid-ask {(x.ask-x.bid).mean():.3f}; minutes left {x.left.value_counts().sort_index().to_dict()}")

"""The rules in github.com/ryanfrigo/kalshi-ai-trading-bot, tried on the past Bitcoin 15-minute markets. Rewritten here from reading its code: nothing from that project is run.
All these markets were used before to pick our own rules, so a good number here is a reason to test, not proof."""
import json, numpy as np, pandas as pd, warnings
from improve import load, first, fit, maker, D; from common import fee, boot
warnings.filterwarnings("ignore"); d = load(); d = d[d.spread <= .0301].copy(); OUT = {}
print(f"{d.ticker.nunique()} markets, {d.day.min()} to {d.day.max()}")
def line(n, y, key=None):
    if len(y) < 20: print(f"  {n:58s} n={len(y)}"); return
    lo, hi = boot(y); print(f"  {n:58s} n={len(y):5d} won {y.win.mean():6.1%} needed {(y.win-y.pnl).mean():6.1%}  {100*y.pnl.mean():+.2f} ({100*lo:+.1f} to {100*hi:+.1f})")
    if key: OUT[key] = dict(n=len(y), won=round(100*y.win.mean(),1), c=round(100*y.pnl.mean(),2), lo=round(100*lo,1), hi=round(100*hi,1))
def buy(x, up):
    y = x.copy(); y["side_up"] = up; y["win"] = y.side_up == y.yes; y["cost"] = np.where(y.side_up, y.ask, 1-y.bid); y["pnl"] = y.win-y.cost-fee(y.cost); return y

print("\n1. ITS MATH-ONLY RULE ('safe compounder'): buy NO above 80c when its own estimate beats the price by 3c")
def est(q):      # its table for markets under 24 hours; q = chance of the other side
    return np.select([q<=.05, q<=.10, q<=.15], [np.minimum(.99,1-q+.04), np.minimum(.98,1-q+.03), np.minimum(.97,1-q+.02)], np.minimum(.96,1-q+.01))
for nm, up in (("NO only, as written", [False]), ("either side", [False, True])):
    x = pd.concat([buy(d, u) for u in up]); q = np.where(x.side_up, 1-x.mid, x.mid); x["edge"] = est(q)-x.cost
    s = x[(q <= .20) & (x.cost >= .80) & (x.edge >= .03-1e-9)]; line(f"{nm}, buy at the asking price", first(s), "compounder_"+("no" if len(up)==1 else "both"))
    if len(up) == 1:
        for st, l in ((True,"fills only if the price goes past us"),(False,"any touch fills")): line(f"{nm}, wait 1 minute at the best bid; {l}", maker(first(s), st), "compounder_wait_"+("strict" if st else "touch"))
print("  what it assumes against what happened (either side, all minutes):")
x = pd.concat([buy(d, u) for u in (False, True)]); x["q"] = np.where(x.side_up, 1-x.mid, x.mid); x["guess"] = est(x.q); A = []
for a, b in ((0,.05),(.05,.10),(.10,.15),(.15,.20)):
    y = x[(x.q>a)&(x.q<=b)]; print(f"    priced {1-b:.0%} to {1-a:.0%}: market says {1-y.q.mean():.1%}, it assumes {y.guess.mean():.1%}, really won {y.win.mean():.1%}  (n={len(y)})"); A.append(dict(lo=1-b, hi=1-a, market=round(100*(1-y.q.mean()),1), assumed=round(100*y.guess.mean(),1), real=round(100*y.win.mean(),1), n=len(y)))
OUT["assumption"] = A

print("\n2. ITS STOP-LOSS AND PROFIT TARGET, on the trades your settings pick")
z = d.z.abs(); main = d.left.between(8,11)&(d.mult>1.2)&(z>=1); late = d.left.between(1,5)&(d.mult<=1.2)&(d.gap>=300)&(z>=1)
T = first(d[main|late]).copy(); T["side_up"] = T.up; T["rule"] = np.where(T.mult>1.2,"main","late"); M = T[T.rule=="main"]
after = d.sort_values("ts").groupby("ticker"); path = {k: g[["ts","bid","ask"]].values for k, g in after if k in set(T.ticker)}
def exits(X, stop, take):
    R = []
    for r in X.itertuples():
        out = None
        for ts, b, a in path[r.ticker]:
            if ts <= r.ts: continue
            v = b if r.side_up else 1-a      # what we could really sell for
            if (stop and v <= r.cost*(1-stop)+1e-9) or (take and v >= min(.99, r.cost*(1+take))-1e-9): out = v; break
        R.append((out-r.cost-fee(r.cost)-fee(out)) if out is not None else r.pnl)
    y = X.copy(); y["pnl"] = R; y["win"] = y.pnl > 0; return y
line("your settings, hold to the end", T, "sam"); line("main rule, hold to the end", M, "hold")
for st, tk, k in ((.07,.20,"stop7_take20"),(.05,.30,"stop5_take30"),(.10,.15,"stop10_take15"),(.15,None,"stop15"),(.5,None,"stop50"),(None,.20,"take20")): line(f"main rule, stop {st and f'{st:.0%}' or 'none'}, profit target {tk and f'{tk:.0%}' or 'none'}", exits(M, st, tk), k)

print("\n3. ITS METHOD: work out a chance, buy only if it beats the price by enough after fees. Learned on earlier months only, judged month by month")
def F(x, price):
    zc = x.z.clip(-6,6); t = x.left/10; c = [np.ones(len(x)), zc, zc*t, zc*np.abs(zc)/3]
    if price: p = x.mid.clip(.004,.996); L = np.log(p/(1-p)); c += [L, L*t, L*np.abs(L)/5]
    return np.c_[tuple(c)]
mo = d.day.str[:7]; months = sorted(mo.unique()); P = {}
for nm, price in (("BTC's distance only", False), ("distance and Kalshi's price", True)):
    x = d[d.left.between(1,14)].copy(); m_ = x.day.str[:7]; p = pd.Series(np.nan, x.index)
    for k in months[2:]: tr = x[m_ < k]; w = fit(F(tr, price), tr.yes.values.astype(float)); te = m_ == k; p[te] = 1/(1+np.exp(-F(x[te], price)@w))
    x["p"] = p; x = x.dropna(subset=["p"]); o = x.yes.values.astype(float); ll = lambda q: -np.mean(o*np.log(q)+(1-o)*np.log(1-q)); qm = x.mid.clip(.002,.998).values; qp = x.p.clip(.002,.998).values
    print(f"  {nm}: Brier score {np.mean((x.p-o)**2):.4f}, Kalshi's price {np.mean((x.mid-o)**2):.4f} (lower is better); log loss {ll(qp):.4f} against {ll(qm):.4f}"); OUT["brier_"+("both" if price else "distance")] = [round(float(np.mean((x.p-o)**2)),4), round(float(np.mean((x.mid-o)**2)),4)]
    eu, ed = x.p-x.ask-fee(x.ask), (1-x.p)-(1-x.bid)-fee(x.bid); y = buy(x, eu >= ed); y["edge"] = np.maximum(eu, ed); y["pw"] = np.where(y.side_up, y.p, 1-y.p); P[price] = y
    for e in (.01,.02,.03,.04,.05,.08):
        s = first(y[y.edge >= e]); line(f"edge {100*e:.0f}c or more, any minute", s, f"edge{int(100*e)}_"+("both" if price else "distance"))
        if len(s) >= 20: print(f"{'':61s}said it would win {s.pw.mean():.1%}, really won {s.win.mean():.1%}")
    for e in (.02,.03,.05):
        line(f"edge {100*e:.0f}c, side BTC is on, above 30c", first(y[(y.edge >= e)&(y.side_up == y.up)&(y.cost > .30)]), f"with{int(100*e)}_"+("both" if price else "distance"))
        line(f"edge {100*e:.0f}c, and your rules agree", first(y[(y.edge >= e)&(y.side_up == y.up)&((y.left.between(8,11)&(y.mult>1.2)&(y.z.abs()>=1))|(y.left.between(1,5)&(y.mult<=1.2)&(y.gap>=300)&(y.z.abs()>=1)))]), f"agree{int(100*e)}_"+("both" if price else "distance"))
S = T[T.day >= months[2]+"-01"]; line("your settings over the same months", S, "sam_same"); line("your main rule over the same months", S[S.rule=="main"], "main_same")

print("\n4. LOSS LIMITS, on your settings at $10 a trade, in the order they happened")
s = T.sort_values("ts").copy(); s["usd"] = 10/s.cost*s.pnl
def run(day_stop=None, giveback=None, dd=None, bank=1000):
    eq, peak, res, halted = bank, bank, [], 0
    for day, g in s.groupby("day"):
        cum = top = 0
        for u in g.usd:
            if (day_stop and cum <= -day_stop) or (giveback and top >= 20 and cum <= top*(1-giveback)) or (dd and eq <= peak*(1-dd)): halted += 1; continue
            cum += u; eq += u; top = max(top, cum); peak = max(peak, eq)
        res.append(cum)
    c = np.cumsum(res); return dict(total=round(sum(res)), worst_day=round(min(res)), drawdown=round((np.maximum.accumulate(np.r_[0,c])-np.r_[0,c]).max()), skipped=halted)
OUT["limits"] = {}
for k, a in {"no limits":{}, "stop for the day at -$50 (yours, the GitHub bot's 5% of $1,000)":dict(day_stop=50), "stop for the day at -$30":dict(day_stop=30), "stop after giving back a third of a gain over $20":dict(giveback=1/3), "-$30 and giving back a third":dict(day_stop=30, giveback=1/3), "15% below the peak, forever":dict(dd=.15), "10% below the peak, forever":dict(dd=.10)}.items(): r = run(**a); OUT["limits"][k] = r; print(f"  {k:66s} {r}")
print(f"  trades {len(s)}, days {s.day.nunique()}")
json.dump(OUT, open(D/"report"/"github_rules.json","w"), indent=1)

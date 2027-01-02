"""Sam asked on 1 Jan 2027 whether Main should look more often than once a minute before it sells. Uses the live prices saved every 2 to 6 seconds since 28 Dec: Bitcoin, and what buyers pay on Kalshi.
Bets: Main's 1.2x rule on every recorded market, first fit from 11 to 8 minutes left. Ends come from Kalshi's own index at the close. Rules fixed before looking. Few bets, so this can show harm, not prove gain.
Run: uv run --no-sync python study/fast_sale.py"""
import bisect, glob, gzip, json, math, sys, numpy as np
fee = lambda p: .07*p*(1-p)
M = sorted((json.load(gzip.open(f)) for f in glob.glob("data/prices/*.gz")), key=lambda m: m["close"])
px = sorted({int(t//60): p for m in M for t, p in m.get("coinbase", [])}.items()); MIN = [a for a, _ in px]; PX = [b for _, b in px]
def usual(t):      # one normal minute in dollars, past hour
    i = bisect.bisect_left(MIN, int(t//60)); a = [(MIN[j], PX[j]) for j in range(max(0, i-61), i)]; r = [math.log(y[1]/x[1]) for x, y in zip(a, a[1:]) if y[0]-x[0] == 1]
    return float(np.std(r, ddof=1))*a[-1][1] if len(r) >= 30 else None
def at(line, t, old=12):
    i = bisect.bisect_right(line, t, key=lambda x: x[0])-1; return line[i] if i >= 0 and t-line[i][0] <= old else None
def chance_table():      # what buyers pay for a side with this lead and time left, learned from the markets where it was saved, for the two days before it was
    X, Y = [], []
    for m in M:
        for o in (m.get("odds") or [])[::4]:
            left = (m["close"]-o[0])/60; c, v = at(m["coinbase"], o[0]), usual(o[0])
            if left > .9 and c and v and o[1] and o[2] and o[1]+o[2]-1 <= .0301: z = (c[1]-m["target"])/(v*math.sqrt(left)); mid = min(.99, max(.01, (o[1]+1-o[2])/2)); X.append([1, z, z*abs(z), z*math.sqrt(left)]); Y.append(math.log(mid/(1-mid)))
    X, Y = np.array(X), np.array(Y); w = np.linalg.lstsq(X, Y, rcond=None)[0]; print(f"price guess: off by {100*np.mean(np.abs(1/(1+np.exp(-X@w))-1/(1+np.exp(-Y)))):.1f}c on average"); return w
def fill_in():
    w = chance_table()
    for m in M:
        if m.get("odds") or not m.get("coinbase"): continue
        m["odds"] = []; m["guess"] = True
        for t, p in m["coinbase"]:
            left = (m["close"]-t)/60; v = usual(t)
            if left > .5 and v: z = (p-m["target"])/(v*math.sqrt(left)); q = 1/(1+math.exp(-(w@[1, z, z*abs(z), z*math.sqrt(left)]))); m["odds"].append([t, min(.995, q+.005), min(.995, 1-q+.005)])
def bet(m, first=660, stop=480, z=1, low=.3, high=1/1.2):
    end = [p for t, p in m.get("kalshi", []) if t >= m["close"]-3]
    if not end or not m.get("odds") or not m.get("coinbase"): return None
    won_up = np.mean([p for t, p in m["kalshi"] if t > m["close"]-60]) >= m["target"]
    for t in range(int(m["close"]-first), int(m["close"]-stop), 5):
        c, o, v = at(m["coinbase"], t), at(m["odds"], t), usual(t)
        if not c or not o or not v or o[1] is None or o[2] is None or o[1]+o[2]-1 > .0301: continue
        gap = c[1]-m["target"]; up = gap > 0; cost = o[1] if up else o[2]
        if abs(gap) >= z*v*math.sqrt((m["close"]-t)/60) and low < cost < high: return dict(m=m, t=t, up=up, cost=cost, win=bool(up == won_up), v=v)
def sell(b, every, span, near, k, again=1, floor=0, last=60):
    """every: seconds between looks. span: minutes of speed. near: minutes ahead, None = no speed. k: holds while this many normal moves ahead. again: looks in a row that must agree."""
    m, s = b["m"], 1 if b["up"] else -1; n = 0; t = (b["t"]+30)//every*every+every
    while t <= m["close"]-last+2:
        c, o = at(m["coinbase"], t+1), at(m["odds"], t+1)
        if c and o and o[1] is not None and o[2] is not None:
            left = (m["close"]-t)/60; lead = s*(c[1]-m["target"]); past = max(t-60*span, b["t"]); q = at(m["coinbase"], past); v = usual(t) or b["v"]
            speed = (lead-s*(q[1]-m["target"]))/((t-past)/60) if q and t-past >= 30 else 0; z = lead/(v*math.sqrt(left)); p = 1-(o[2] if b["up"] else o[1])
            hit = z < k and (near is None or lead+near*speed < 0); n = n+1 if hit else 0
            if n >= again and p >= max(.01, floor): return p, z, left
        t += every
R = np.random.default_rng(0)
def use(bets, name):
    global B, H, D
    B = bets; H = np.array([(b["win"]-b["cost"]-fee(b["cost"]))/b["cost"]*10 for b in B]); D = np.array([int(b["m"]["close"]) for b in B]); print(f"\n{name}: {len(B)} bets in {len(set(D))} markets, won {np.mean([b['win'] for b in B]):.1%}, paid {100*np.mean([b['cost'] for b in B]):.1f}c")
def show(name, **k):
    S = [sell(b, **k) for b in B]; v = np.array([h if s is None else 10/b["cost"]*(s[0]-fee(s[0])-b["cost"]-fee(b["cost"])) for h, s, b in zip(H, S, B)]); w = [b["win"] for s, b in zip(S, B) if s]; t = np.r_[0, v.cumsum()]
    u = np.unique(D); g = np.array([(v-H)[D == d].sum() for d in u]); lo, hi = np.percentile(g[R.integers(0, len(u), (4000, len(u)))].sum(1), [2.5, 97.5])
    print(f"{name:52} ${v.sum():+7.1f}  against holding {(v-H).sum():+6.1f} ({lo:+.0f} to {hi:+.0f})  worst fall ${(np.maximum.accumulate(t)-t).max():4.0f}  sold {len(w):3}, {np.mean(w) if w else 0:.0%} would have won, at {100*np.mean([s[0] for s in S if s]) if w else 0:.0f}c")
def every_rule():
    print(f"{'hold':52} ${H.sum():+7.1f}")
    for e in (60, 30, 10, 5):
        for k in (99, 1, .75, .5, .25, .1): show(f"every {e}s, on course, holds from {k} moves", every=e, span=3, near=1, k=k)
    for e, a in ((10, 2), (10, 3), (5, 3), (5, 6)):
        for k in (99, .5, .25): show(f"every {e}s, {a} looks agree, holds from {k}", every=e, span=3, near=1, k=k, again=a)
    for sp in (1, 2): show(f"every 10s, {sp} min of speed, holds from .5", every=10, span=sp, near=1, k=.5)
    for e in (60, 10):
        for k in (0, .25): show(f"every {e}s, no speed, under {k} moves", every=e, span=3, near=None, k=k)
    for a in (3, 6): show(f"every 10s, {a} looks agree, crossed", every=10, span=3, near=None, k=0, again=a)
WIDE = [dict(first=x, stop=x-60, z=.5, low=.6, high=.9) for x in (720, 600, 480, 360, 240)]
if __name__ == "__main__":
    use([b for m in M if (b := bet(m))], "Main's 1.2x rule, real prices"); every_rule()
    use([b for m in M for k in WIDE if (b := bet(m, **k))], "Wider: Bitcoin's side at 60 to 90c, half a normal move ahead, up to five starts a market, real prices"); every_rule()
    fill_in(); use([b for m in M if (b := bet(m))], "Main's 1.2x rule, prices guessed for the first two days"); every_rule()
    use([b for m in M for k in WIDE if (b := bet(m, **k))], "Wider, prices guessed for the first two days"); every_rule()

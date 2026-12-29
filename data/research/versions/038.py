"""The one file the research loop changes. See research/program.md."""
import numpy as np, pandas as pd

def lg(p): p = np.clip(p, .004, .996); return np.log(p/(1-p))

def grow(d, names):
    """Each number on its own and scaled by the time left."""
    t = d.left.values/10; f = [np.ones(len(d)), t]
    for k in names: v = np.nan_to_num(d[k].values.astype(float)); f += [v, v*t]
    return np.column_stack(f)

def fit(A, y, start, hold):
    """Starts from Kalshi's price; everything has to earn its say against `hold`."""
    w = np.zeros(A.shape[1]); s = A.std(0); s[s == 0] = 1; B = A/s
    for _ in range(12): p = 1/(1+np.exp(-np.clip(start+B@w, -30, 30))); w += np.linalg.solve(B.T@(B*(p*(1-p))[:, None])+hold*np.eye(len(w)), B.T@(y-p)-hold*w)
    return w/s

def more(d):
    """Extra measurements."""
    d = d.copy(); d["q"] = lg(d.mid.values); d["qq"] = d.q*d.q.abs()/3; left = np.maximum(d.left-1+1/3, .1); sg = np.sign(d.q)
    for n, v in (("60", d.vol/d.px*d.px), ("15", d.vol15), ("240", d.vol240), ("1440", d.vol1440)): d["b"+n] = np.clip((d.delta+d.basis)/(v*np.sqrt(left)), -6, 6)
    d["bz"] = d.b60; d["bs"] = np.clip(d.basis/d.vol, -3, 3)
    d["calm"] = np.log(d.vol15/d.vol)*d.q; d["day"] = np.log(d.vol/d.vol1440)*d.q; h = 2*np.pi*d.hour/24; d["hs"], d["hc"] = np.sin(h)*d.q, np.cos(h)*d.q
    d["size"] = np.log1p(d.vol_k if "vol_k" in d else 0)*d.q; rng = (d.tr_high-d.tr_low); d["spot"] = np.where(rng > .005, (d.mid-d.tr_low)/rng.replace(0, np.nan)-.5, 0); d["wide"] = rng.fillna(0)*d.q
    d["fav"] = sg; d["sp"] = d.spread*sg*30; return d

def logit(train, test, names, hold=300.):
    a, b = more(train), more(test); w = fit(grow(a, names), a.yes.values.astype(float), a.q.values, hold); return 1/(1+np.exp(-(b.q.values+grow(b, names)@w)))

TREND = ["r1n", "r5n", "r15n", "r60n", "ema", "rsi", "range", "newhi", "dq", "split"]

def rule(d, hi=11, lo=8, need=1., most=1/1.2, least=0.):
    bd = d.delta+d.basis; up = np.where(bd > 0, 1, -1); cost = np.where(up > 0, d.ask, 1-d.bid)
    return np.where(d.left.between(lo, hi) & (cost < most) & (cost > least) & (bd.abs() >= need*d.vol*np.sqrt(d.left)), up, 0)
def usd(d, side):
    x = d.assign(s=side); x = x[x.s != 0].drop_duplicates("ticker"); c = np.where(x.s > 0, x.ask, 1-x.bid); g = 10/c*(((x.s > 0) == x.yes)-c-.07*c*(1-c)); return g.groupby(x.day).sum().reindex(d.day.unique(), fill_value=0.)
def settings(train, d):
    best = {}; H, L, N, M = (10, 11, 12, 13), (6, 7, 8), (.8, .9, 1., 1.1, 1.25), (.8, 1/1.2, .87, .9)
    for i, h in enumerate(H):
        for j, l in enumerate(L):
            for k, n in enumerate(N):
                for m, c in enumerate(M): u = usd(train, rule(train, h, l, n, c)); best[i, j, k, m] = u.mean()-u.std()/len(u)**.5
    near = lambda a: np.mean([v for b, v in best.items() if sum(abs(x-y) for x, y in zip(a, b)) <= 1]); a = max(best, key=near); return rule(d, H[a[0]], L[a[1]], N[a[2]], M[a[3]])

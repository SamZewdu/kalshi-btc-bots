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

def predict(train, test):
    from sklearn.ensemble import HistGradientBoostingRegressor as H
    a, b = more(train), more(test); F = ["q", "left", "bz", "bs", "b15", "b240", "b1440", "spot", "busy"]+TREND; v = (a.mid*(1-a.mid)).clip(.02); m = H(learning_rate=.03, max_iter=60, max_leaf_nodes=6, min_samples_leaf=4000, l2_regularization=500, random_state=0).fit(a[F], (a.yes-a.mid)/v, sample_weight=v)
    q = lg(logit(train, test, ["bz", "bs"]))+.5*m.predict(b[F]); return 1/(1+np.exp(-q))

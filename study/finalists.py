"""The few rules that go on to the markets nobody has looked at.  python finalists.py [untouched]"""
import sys, numpy as np, pandas as pd, search as S; from common import fee, boot
def rules(x):
    """side-aware masks; +1 = buy up, -1 = buy down"""
    m5 = x.r5/x.vol/5**.5; up = np.where(x.delta >= 0, 1, -1); c = np.where(up > 0, x.ask, 1-x.bid); mv = up*m5; z = x.z.abs()
    main = x.left.between(8,11)&(c < 1/1.2)&(z >= 1); late = x.left.between(1,5)&(c >= 1/1.2)&(c < 1)&(x.delta.abs() >= 300)&(z >= 1)
    return {"A. Your settings now": (up, main|late), "B. Your main rule only": (up, main),
            "C. Your main rule, only after a 5-min BTC move our way": (up, main&(mv >= 1)),
            "D. 10-11 min left, follow a sharp 5-min BTC move": (up, x.left.between(10,11)&(mv >= 1)&(c < .95)),
            "E. 11 min left, buy down after a sharp 5-min fall": (np.full(len(x),-1), (x.left == 11)&(m5 <= -1)&(1-x.bid < .95)&(1-x.bid > 0))}
def score(x, how):
    if how == "buy now": return x.assign(pnl=np.where(x.side > 0, x.yes, 1-x.yes)-x.c-fee(x.c))
    e, st = 1e-9, how == "limit, strict"; x = x[x.left >= 2]; b = np.where(x.side > 0, x.bid, 1-x.ask)
    hit = np.where(x.side > 0, (x.tr_low_n < x.bid-e) if st else (x.tr_low_n <= x.bid+e), (x.tr_high_n > x.ask+e) if st else (x.tr_high_n >= x.ask-e))
    return x.assign(pnl=np.where(x.side > 0, x.yes, 1-x.yes)-b, c=b)[hit]
def report(d, parts):
    out = []
    for nm, (side, k) in rules(d).items():
        x = d.assign(side=side)[k]; x = x.assign(c=np.where(x.side > 0, x.ask, 1-x.bid)).sort_values(["ticker","ts"]).drop_duplicates("ticker")
        for how in ("buy now","limit, strict","limit, touch"):
            s = score(x, how)
            for p, f in parts.items():
                t = s[f(s)]
                if len(t) > 30: lo, hi = boot(t); out.append(dict(rule=nm, how=how, part=p, n=len(t), won=round(100*np.where(t.side > 0, t.yes, 1-t.yes).mean(),1), cents=round(100*t.pnl.mean(),2), lo=round(100*lo,1), hi=round(100*hi,1), z=round(t.pnl.sum()/np.sqrt((t.c*(1-t.c)).sum()),2)))
    r = pd.DataFrame(out); r["range"] = [f"{a:+.1f} to {b:+.1f}" for a,b in zip(r.lo,r.hi)]; return r
if __name__ == "__main__":
    pd.set_option("display.width",220); pd.set_option("display.max_colwidth",70)
    d = pd.read_parquet(S.L/"search"/"table.parquet"); C = "2026-11-05"
    r = report(d, {"older": lambda s: s.day < C, "recent": lambda s: s.day >= C, "all": lambda s: s.day > ""}); print(r.drop(columns=["lo","hi"]).to_string(index=False))

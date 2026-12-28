"""Three follow-ups to search.py: rules judged on all days together, limit orders with no fee, and a model that combines weak signals. Same markets as search.py; the untouched ones are never read."""
import sys, numpy as np, pandas as pd, time
import search as S; from common import fee
d = pd.read_parquet(S.L/"search"/"table.parquet"); CUT = "2026-11-05"; T0 = time.time()
d["mid_n"] = (d.bid_n+d.ask_n)/2
def allrules(kind, seed=None):
    """every rule's first-period and second-period count, profit and variance"""
    U = None if seed is None else pd.Series(np.random.default_rng(seed).random(d.ticker.nunique()), index=d.ticker.unique()); out = []
    for left in range(1 if kind == "now" else 2, 15):
        x = d[d.left == left]; a = (x.day < CUT).values; m = (x.mid if kind == "now" else x.mid_n).values
        y = x.yes.values.astype(float) if U is None else (x.ticker.map(U).values < m).astype(float)
        for s in (1,-1):
            names, C, c = S.PRE[left, s] if (left, s) in S.PRE else S.PRE.setdefault((left, s), S.conditions(x, s)); K = len(names); iu = np.triu_indices(K); f = np.ones(len(x), bool); pay = c + fee(c)
            if kind != "now":
                pay = np.where(s > 0, x.bid, 1-x.ask); e = 1e-9; st = kind == "limit, strict"
                f = np.where(s > 0, (x.tr_low_n < x.bid-e) if st else (x.tr_low_n <= x.bid+e), (x.tr_high_n > x.ask+e) if st else (x.tr_high_n >= x.ask-e)) & np.isfinite(m)
            p = (y if s > 0 else 1-y) - pay; v = np.maximum(pay*(1-pay), 1e-4)
            for bn, lo, hi in S.BANDS:
                k = (c > lo)&(c <= hi)&(c > 0)&(c < 1)&f; q = [S.sums(C[k&h], p[k&h].astype(np.float32), v[k&h].astype(np.float32)) for h in (a,~a)]
                out.append(pd.DataFrame(dict(left=left, side="up" if s > 0 else "down", band=bn, i=iu[0], j=iu[1], **{f"{n}{h+1}": q[h][z][iu] for h in (0,1) for z,n in enumerate("nab")})))
    r = pd.concat(out, ignore_index=True); r = r[(r.n1 >= 150)&(r.n2 >= 100)]
    r["c1"], r["c2"] = 100*r.a1/r.n1, 100*r.a2/r.n2; r["t1"], r["t2"] = r.a1/r.b1**.5, r.a2/r.b2**.5; r["t"] = (r.a1+r.a2)/(r.b1+r.b2)**.5; r["names"] = 0
    return r.drop_duplicates(["left","side","n1","n2","a1","a2"])
def summary(r):
    top = r.nlargest(100, "t1"); return dict(rules=len(r), best_t=round(r.t.max(),2), over3=int((r.t > 3).sum()), over35=int((r.t > 3.5).sum()), top100_first=round(top.c1.mean(),2), same100_second=round(top.c2.mean(),2))
def show(r, k=14):
    x = r[(r.a1 > 0)&(r.a2 > 0)].nlargest(k, "t").copy(); N = S.PRE[8,1][0]; x["rule"] = [f"{N[i]}" + (f" & {N[j]}" if i != j else "") for i,j in zip(x.i,x.j)]; print(x[["left","side","band","rule","n1","c1","n2","c2","t1","t2","t"]].round(2).to_string(index=False))
if __name__ == "__main__":
    pd.set_option("display.width",250); pd.set_option("display.max_columns",30); pd.set_option("display.max_colwidth",90); kind = sys.argv[1]
    r = allrules(kind); print("\n==", kind, "\nREAL", summary(r)); show(r); q = pd.DataFrame([summary(allrules(kind, i)) for i in range(int(sys.argv[2]))]); print("LUCK", kind, "best_t", sorted(q.best_t), "over3", sorted(q.over3), "| second period of first period's top 100:", q.same100_second.round(1).tolist(), f"[{time.time()-T0:.0f}s]")

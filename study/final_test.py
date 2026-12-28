"""The one look at the untouched older markets, using the rules locked in finalists.py at 10:34 PM on 26 Dec. Don't tune anything on this output."""
import numpy as np, pandas as pd, improve, search as S, finalists as F; from pathlib import Path; from common import fee
L = S.L; q = pd.read_parquet(L/"quotes.parquet"); u = pd.read_parquet(L/"search"/"untouched.parquet"); X = L/"final"
q[q.ticker.isin(u.ticker)].to_parquet(X/"search"/"quotes.parquet")
for f in ("markets","coinbase"):
    if not (X/f"{f}.parquet").exists(): (X/f"{f}.parquet").symlink_to(L/f"{f}.parquet")
S.L = X; d = S.table(); S.L = L; old = pd.read_parquet(L/"search"/"table.parquet"); assert not set(d.ticker)&set(old.ticker)
print(d.ticker.nunique(), "untouched markets", d.day.min(), d.day.max(), "| up share", round(d.drop_duplicates("ticker").yes.mean(),3), "vs", round(old.drop_duplicates("ticker").yes.mean(),3))
def boot99(x, n=10000):
    g = x.groupby("day").pnl.agg(["sum","count"]).values; s = g[np.random.default_rng(0).integers(0,len(g),(n,len(g)))].sum(1); return np.percentile(100*s[:,0]/s[:,1],[.5,99.5])
pd.set_option("display.width",220); pd.set_option("display.max_colwidth",70)
r = F.report(d, {"UNTOUCHED": lambda s: s.day > ""}); chk = F.report(old, {"older": lambda s: s.day < "2026-11-05"}); print("\npipeline check (should be 877, 1.37):", chk.iloc[0].n, chk.iloc[0].cents); print(r.drop(columns=["lo","hi"]).to_string(index=False))
print("\nbuy now, 99% range (pass = fully above zero), and all 181 days together")
b = pd.concat([old, d], ignore_index=True)
for nm in F.rules(d):
    o = []
    for t in (d, b):
        side, k = F.rules(t)[nm]; x = t.assign(side=side)[k]; x = F.score(x.assign(c=np.where(x.side > 0, x.ask, 1-x.bid)).sort_values(["ticker","ts"]).drop_duplicates("ticker"), "buy now"); o.append((len(x), round(100*x.pnl.mean(),2), *boot99(x).round(1), "$10 each: %+.0f" % (10/x.c*x.pnl).sum()))
    print(f"{nm:58s} untouched {o[0]}  | everything {o[1]}", "PASS" if o[0][2] > 0 else "no pass")

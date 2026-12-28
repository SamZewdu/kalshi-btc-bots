"""Can a model that sees everything at once beat Kalshi's price after fees? Trained on one period, judged on the other."""
import numpy as np, pandas as pd, search as S; from common import fee, boot
from sklearn.ensemble import HistGradientBoostingClassifier as G; from sklearn.linear_model import LogisticRegression as LR; from sklearn.preprocessing import StandardScaler; from sklearn.pipeline import make_pipeline; from sklearn.metrics import log_loss
d = pd.read_parquet(S.L/"search"/"table.parquet"); d = d[(d.left.between(1,14))&d.mid.between(.02,.98)].copy()
d["lm"] = np.log(d.mid/(1-d.mid)); d["dm1"] = d.mid-d.mid_prev; d["dm3"] = d.mid-d.mid3
for k,n in (("r1",1),("r5",5),("r15",15),("r60",60)): d["n"+k] = d[k]/d.vol/n**.5
d["vv"] = d.v10/d.vol; d["vd"] = d.vol/d.vday; d["lv"] = np.log(d.vol); d["zl"] = d.z*d.lm.abs(); d["hs"], d["hc"] = np.sin(d.h/24*2*np.pi), np.cos(d.h/24*2*np.pi)
F = ["lm","z","delta","dm1","dm3","nr1","nr5","nr15","nr60","vv","vd","lv","zl","hs","hc","left","spread","p1","p2","p3","wd"]
X = d[F].replace([np.inf,-np.inf],np.nan).clip(-1e4,1e4); y = d.yes.astype(int); a = (d.day < "2026-11-05").values
for nm, mk in (("logistic", lambda: make_pipeline(StandardScaler(), LR(C=.02, max_iter=300))), ("boosted trees", lambda: G(max_iter=120, learning_rate=.04, max_leaf_nodes=8, min_samples_leaf=600, l2_regularization=20))):
    for tr, te, w in ((a,~a,"learn older, judge recent"),(~a,a,"learn recent, judge older")):
        Z = X.fillna(0) if nm == "logistic" else X; p = mk().fit(Z[tr], y[tr]).predict_proba(Z[te])[:,1]; x = d[te].assign(p=p)
        print(f"{nm}, {w}: error {log_loss(y[te],p):.5f} vs Kalshi's own price {log_loss(y[te],x.mid):.5f}")
        for mg in (0,.01,.02,.03):
            u, dn = x.p-x.ask-fee(x.ask), (1-x.p)-(1-x.bid)-fee(1-x.bid); s = x.assign(e=np.maximum(u,dn), up=u >= dn); s = s[s.e > mg].sort_values(["ticker","ts"]).drop_duplicates("ticker")
            if len(s) < 50: continue
            c = np.where(s.up, s.ask, 1-s.bid); s["pnl"] = np.where(s.up, s.yes, 1-s.yes)-c-fee(c); lo, hi = boot(s); print(f"   edge over {100*mg:.0f}c: {len(s):5d} trades {100*s.pnl.mean():+.2f}c ({100*lo:+.1f} to {100*hi:+.1f})")

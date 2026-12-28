"""Score Sam's two rules. One trade per market: the first minute in the window where every condition holds."""
import itertools, sys, json, numpy as np, pandas as pd
from common import *
def rule(d, lo, hi, gap, mlo=1.0, mhi=99, slip=0.0, delay=False):
    x = d[(d.left >= lo) & (d.left <= hi) & (d.gap >= gap) & (d.mult > mlo) & (d.mult <= mhi)]
    x = x.sort_values("ts").drop_duplicates("ticker").copy()
    c = (x.cost_next if delay else x.cost) + slip
    x = x[(c > 0) & (c < 1)]; c = c[x.index]; x["cost"] = c
    x["pnl"] = x.win - c - fee(c); return x
def line(x):
    if len(x) < 5: return dict(n=len(x))
    lo, hi = boot(x)
    return dict(n=len(x), win=round(x.win.mean(),4), cost=round(x.cost.mean(),4), need=round((x.cost+fee(x.cost)).mean(),4),
                pnl_c=round(100*x.pnl.mean(),2), lo=round(100*lo,2), hi=round(100*hi,2), roi=round(100*x.pnl.sum()/x.cost.sum(),2),
                days_up=f"{(x.groupby('day').pnl.sum()>0).sum()}/{x.day.nunique()}")
if __name__ == "__main__":
    pd.set_option("display.width",220); pd.set_option("display.max_rows",300); pd.set_option("display.max_columns",30)
    d = load(); days = sorted(d.day.unique()); cut = days[20]; tr, te = d[d.day < cut], d[d.day >= cut]
    print("train days", days[0], days[19], "test", cut, days[-1])
    print("\n# Main rule: 8-11 min left, multiplier > 1.2")
    print(pd.DataFrame([dict(gap=g, **line(rule(d,8,11,g,1.2))) for g in (0,25,50,75,100,125,150,200,250,300)]).to_string())
    print("\n# same, fill one minute late"); print(pd.DataFrame([dict(gap=g, **line(rule(d,8,11,g,1.2,delay=True))) for g in (0,50,100,150,200)]).to_string())
    print("\n# same, 1c worse"); print(pd.DataFrame([dict(gap=g, **line(rule(d,8,11,g,1.2,slip=.01))) for g in (0,50,100,150,200)]).to_string())
    print("\n# exact minute x gap, mult>1.2: cents per contract / n")
    G=(0,25,50,75,100,150,200)
    print(pd.DataFrame({t:{g:"%.1f /%d"%((lambda x:(100*x.pnl.mean(),len(x)))(rule(d,t,t,g,1.2))) for g in G} for t in range(3,15)}).to_string())
    print("\n# Second rule: multiplier <= 1.2, gap >= g, under M min left")
    print(pd.DataFrame([dict(M=M,gap=g, **line(rule(d,1,M,g,1.0,1.2))) for M in (2,3,4,5,6,8) for g in (50,75,100,150,200,300)]).to_string())
    # search on first 20 days, judge on last 10
    for name, mlo, mhi in (("main",1.2,99),("late",1.0,1.2)):
        R=[]
        for hi in range(2,15):
            for lo in range(1,hi+1):
                for g in (0,25,50,75,100,125,150,200,250,300):
                    x=rule(tr,lo,hi,g,mlo,mhi)
                    if len(x)>=100: R.append((x.pnl.mean(),lo,hi,g,len(x)))
        R.sort(reverse=True); print(f"\n# {name}: searched {len(R)} settings on train; {sum(r[0]>0 for r in R)} profitable. Top 10 then on test")
        out=[]
        for p,lo,hi,g,n in R[:10]: out.append(dict(window=f"{lo}-{hi}",gap=g,train_c=round(100*p,2),train_n=n,**{"test_"+k:v for k,v in line(rule(te,lo,hi,g,mlo,mhi)).items()}))
        print(pd.DataFrame(out).to_string())
        tt=[100*rule(te,lo,hi,g,mlo,mhi).pnl.mean() for p,lo,hi,g,n in R[:max(1,len(R)//10)]]; print("top 10% of train settings: average test result, cents/contract:", round(np.nanmean(tt),2))
    # does price gap know anything the Kalshi price doesn't?
    print("\n# logistic: outcome ~ kalshi logit + z ; z = gap to target / expected move")
    for t in range(2,14):
        x=d[d.left==t]; mid=((x.bid+x.ask)/2).clip(.005,.995); L=np.log(mid/(1-mid)).values; z=(x.delta/(x.vol*np.sqrt(t))).clip(-6,6).values
        X=np.c_[np.ones(len(x)),L,z]; y=x.yes.values.astype(float); w=np.zeros(3)
        for _ in range(40):
            p=1/(1+np.exp(-X@w)); H=X.T@(X*(p*(1-p))[:,None]); w=w+np.linalg.solve(H,X.T@(y-p))
        se=np.sqrt(np.diag(np.linalg.inv(H))); print(f"left={t:2d} kalshi={w[1]:.2f}±{1.96*se[1]:.2f}  gap={w[2]:+.2f}±{1.96*se[2]:.2f}")
    # Robinhood's own prices
    print("\n# Robinhood's own prices")
    for iv in ("5minute","minute"):
        r=pd.read_parquet(D/f"robinhood_{iv}.parquet").set_index("ts").robinhood
        for adj in (0,5.7):
            e=load(r-adj)
            for lo,hi in ((10,10),(5,5),(8,11)):
                print(iv,"adj",adj,(lo,hi)); print(pd.DataFrame([dict(gap=g,**line(rule(e,lo,hi,g,1.2))) for g in (0,50,100,150)]).to_string())

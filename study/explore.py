import numpy as np, pandas as pd
from common import *
pd.set_option("display.width",200); pd.set_option("display.max_rows",200)
c=pd.read_parquet(D/"coinbase.parquet").set_index("ts").coinbase; b=pd.read_parquet(D/"bitstamp.parquet").set_index("ts").bitstamp
m=pd.read_parquet(D/"markets.parquet"); m["settle"]=m.expiration_value.astype(float)
print("strike==prev settle", (m.sort_values("close_ts").floor_strike.values[1:]==m.sort_values("close_ts").settle.values[:-1]).mean())
def desc(n,x): x=x.dropna(); print(f"{n:42s} n={len(x):5d} mean={x.mean():8.2f} med={x.median():8.2f} sd={x.std():7.2f} p95|x|={x.abs().quantile(.95):7.2f}")
for iv in ["15second","minute","5minute","hour"]:
    r=pd.read_parquet(D/f"robinhood_{iv}.parquet").set_index("ts").robinhood
    desc(f"RH {iv} - coinbase", r-c.reindex(r.index)); desc(f"RH {iv} - bitstamp", r-b.reindex(r.index))
s=m.set_index("close_ts").settle
r=pd.read_parquet(D/"robinhood_5minute.parquet").set_index("ts").robinhood
desc("RH 5m close - Kalshi settle(60s avg)", r.reindex(s.index)-s); desc("coinbase close - settle", c.reindex(s.index)-s)
rm=pd.read_parquet(D/"robinhood_minute.parquet").set_index("ts").robinhood
# lead/lag, 1 minute
a=pd.concat([np.log(rm).diff(),np.log(c).diff()],axis=1).dropna(); a.columns=["rh","cb"]
print("1m leadlag corr(rh_t, cb_{t+k})",{k:round(a.rh.corr(a.cb.shift(-k)),3) for k in range(-3,4)})
d=load(); print(len(d), d.ticker.nunique()); print("spread",(d.ask-d.bid).describe().round(3).to_dict())
print(d.gap.describe().round(1).to_dict())
g=d.groupby("left").agg(n=("win","size"),win=("win","mean"),cost=("cost","mean"),gross=("gross","mean"),pnl=("pnl","mean")); print(g.round(4))
bins=[0,10,25,50,75,100,150,200,300,1e9]
d["gb"]=pd.cut(d.gap,bins)
for v in ["win","cost","pnl"]: print(v); print(d.pivot_table(index="gb",columns="left",values=v,observed=True).round(3))
print(d.pivot_table(index="gb",columns="left",values="win",aggfunc="size",observed=True))

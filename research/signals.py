"""The signals of the wider search, 29 Dec 2026. One row a minute, using only what was known at the end of that minute. Positive always means "points Up".
Names starting with x_ say how sure to be, not which way. The list of families was fixed before any result was seen."""
import numpy as np, pandas as pd
from pathlib import Path
S = Path("data/research/signals")
FAMILIES = {
 "EMA crossovers (9 and 21, on 1, 5, 15 min)": ["ema1", "ema5", "ema15"],
 "SMA trends (20, 50, 200)": ["sma20", "sma50", "sma200", "cross1", "cross5"],
 "Trends agreeing from 1 min to 4 hours": ["mtf", "mtfall"],
 "RSI and MACD": ["rsi5", "hot5", "macd1", "hist1"],
 "Bollinger Bands": ["bb1", "bb5", "out1", "out5", "squeeze"],
 "VWAP (1 h, 4 h, day)": ["vw60", "vw240", "vwday"],
 "Breakouts of the 20 min, 1 h, 4 h range": ["br20", "br60", "br240", "brvol"],
 "Stochastic and Ichimoku cloud": ["stoch5", "cloud5"],
 "ADX trend strength": ["adx5"],
 "Volume surges": ["surge1", "surge5"],
 "Order flow: buyers against sellers": ["fl1", "fl5", "fl15", "fl60"],
 "Order flow against the price (absorption)": ["fl15", "r15", "absorb5", "absorb15", "cvd"],
 "Ethereum and Solana moving first": ["eth1", "eth5", "eth15", "sol1", "sol5", "sol15"],
 "Ethereum and Solana order flow": ["ethfl5", "ethfl15", "solfl5", "solfl15"],
 "Futures against spot price": ["perp", "perpday", "perp5"],
 "Funding rate": ["fund", "fundz"],
 "Options volatility against real moves": ["x_dvol", "x_dvolday"],
 "Candle shapes (engulfing, wicks)": ["engulf", "wick5", "wick15"],
 "Round numbers": ["round1000", "round500"],
 "Hour of the day": [f"h{i}" for i in range(24)],
 "Trending or choppy market": ["vr5", "vr15"],
 "Streaks of past 15-minute results": ["prev1", "prev2", "streak"],
 "Regression slope (15 min, 1 h)": ["slope15", "slope60"],
 "Place in the 4 h and 24 h range": ["pos240", "pos1440"],
 "Most similar past charts (2024)": ["twin"]}

def similar(p, s):
    """The last hour's shape, compared with every 5th minute of 2024: how did Bitcoin move in the next 15 minutes after the 200 closest?"""
    from sklearn.neighbors import KDTree
    lags = [1, 3, 6, 10, 15, 25, 40, 60]; X = np.column_stack([(p-p.shift(k)).values/(s.values*np.sqrt(k)) for k in lags]).clip(-4, 4); nxt = ((p.shift(-15)-p)/(s*np.sqrt(15))).clip(-4, 4).values
    ts = p.index.values; ok = np.isfinite(X).all(1); lib = ok & (ts < 1735689600-900) & (ts % 300 == 0) & np.isfinite(nxt); T = KDTree(X[lib]); y = nxt[lib]
    q = ok & (ts >= 1735689600) & ((ts < 1765238400) & (ts % 180 == 0) | (ts >= 1765238400)); out = np.full(len(p), np.nan); i = np.where(q)[0]
    for a in range(0, len(i), 20000): j = i[a:a+20000]; out[j] = y[T.query(X[j], 200, return_distance=False)].mean(1)*10
    return out

def build():
    b, e, o = (pd.read_parquet(S/f"{k}.parquet").set_index("ts") for k in ("btc", "eth", "sol")); p = b.close; F = pd.DataFrame(index=b.index); r = p.diff(); s = r.rolling(60).std().clip(lower=p*5e-6); F["s"] = s; F["p"] = p; F["open"] = b.open; f = lambda k: (p-p.shift(k))/(s*np.sqrt(k)); r1, r5, r15 = f(1), f(5), f(15); F["r15"] = r15
    ema = lambda x, n: x.ewm(span=n, min_periods=n).mean(); back = lambda x: x.reindex(b.index).ffill(limit=300); sg = np.sign; cross = {}; bars = {}
    for m in (1, 5, 15, 60, 240):
        g = (b.index.values+60*m-60)//(60*m)*(60*m); c = b.groupby(g).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), n=("close", "size")); c = c[c.n == m] if m > 1 else c; bars[m] = c      # a candle counts once it has closed
        cross[m] = ema(c.close, 9)-ema(c.close, 21); sd = c.close.diff().rolling(60, min_periods=30).std()
        if m <= 15: F[f"ema{m}"] = back(cross[m]/sd/2)
        if m in (1, 5):
            q = c.close; F[f"cross{m}"] = back((q.rolling(50).mean()-q.rolling(200).mean())/sd/6); mid, w = q.rolling(20).mean(), q.rolling(20).std(); bb = (q-mid)/w.clip(lower=1e-9)/2; F[f"bb{m}"] = back(bb); F[f"out{m}"] = back((bb > 1)*1.-(bb < -1)*1.)
    al = pd.concat([back(sg(x)) for x in cross.values()], axis=1); F["mtf"] = al.mean(axis=1); F["mtfall"] = (F.mtf >= .99)*1.-(F.mtf <= -.99)*1.
    for n in (20, 50, 200): F[f"sma{n}"] = (p-p.rolling(n).mean())/(s*np.sqrt(n))*1.5
    c = bars[5]; q = c.close; ch = q.diff(); w = lambda x: x.ewm(alpha=1/14, min_periods=14).mean(); up, dn = w(ch.clip(lower=0)), w(-ch.clip(upper=0)); rsi = 100*up/(up+dn); F["rsi5"] = back((rsi-50)/20); F["hot5"] = back((rsi > 70)*1.-(rsi < 30)*1.)
    mac = ema(p, 12)-ema(p, 26); F["macd1"] = mac/s; F["hist1"] = (mac-ema(mac, 9))/s; bw = p.rolling(20).std()/s; F["squeeze"] = r5*(bw < bw.rolling(1440, min_periods=700).quantile(.2))
    usd = (b.high+b.low+b.close)/3*b.vol
    for n in (60, 240): F[f"vw{n}"] = (p-usd.rolling(n).sum()/b.vol.rolling(n).sum())/(s*np.sqrt(n))*1.5
    day = (b.index.values-60)//86400; F["vwday"] = (p-usd.groupby(day).cumsum()/b.vol.groupby(day).cumsum())/(s*np.sqrt(np.maximum((b.index.values-60) % 86400/60, 30)))*1.5
    avg = b.vol.rolling(1440, min_periods=700).mean(); v5 = b.vol.rolling(5).mean()/avg
    for n in (20, 60, 240): F[f"br{n}"] = (p > b.high.rolling(n).max().shift(1))*1.-(p < b.low.rolling(n).min().shift(1))*1.
    F["brvol"] = F.br60*np.log1p(v5); F["surge1"] = sg(r1)*np.log1p(b.vol/avg); F["surge5"] = sg(r5)*np.log1p(v5)
    lo, hi = c.low.rolling(14).min(), c.high.rolling(14).max(); F["stoch5"] = back(((q-lo)/(hi-lo)-.5).rolling(3).mean()*2); mid = lambda n: (c.high.rolling(n).max()+c.low.rolling(n).min())/2; a1, a2 = ((mid(9)+mid(26))/2).shift(26), mid(52).shift(26); F["cloud5"] = back((q > np.maximum(a1, a2))*1.-(q < np.minimum(a1, a2))*1.)
    u, d = c.high.diff(), -c.low.diff(); tr = w(pd.concat([c.high-c.low, (c.high-q.shift()).abs(), (c.low-q.shift()).abs()], axis=1).max(axis=1)); pdi, mdi = w(u.where((u > d) & (u > 0), 0.))/tr, w(d.where((d > u) & (d > 0), 0.))/tr; F["adx5"] = back(w(((pdi-mdi).abs()/(pdi+mdi)))*sg(pdi-mdi)*2)
    flow = lambda x, n: (2*x.buy.rolling(n).sum()/x.vol.rolling(n).sum().clip(lower=1e-9)-1)
    for n in (1, 5, 15, 60): F[f"fl{n}"] = flow(b, n)*2
    for n, x in ((5, r5), (15, r15)): z = flow(b, n); z = z/z.rolling(1440, min_periods=700).std(); F[f"absorb{n}"] = (z-x*.6)
    cv = (2*b.buy-b.vol).cumsum(); F["cvd"] = (ema(cv, 45)-ema(cv, 105))/(b.vol.rolling(1440, min_periods=700).mean()*8)
    for k, x in (("eth", e), ("sol", o)):
        sx = x.close.diff().rolling(60).std().clip(lower=x.close*1e-5)
        for n, y in ((1, r1), (5, r5), (15, r15)): F[f"{k}{n}"] = (x.close-x.close.shift(n))/(sx*np.sqrt(n))-y
        for n in (5, 15): F[f"{k}fl{n}"] = flow(x, n)*2
    fut = pd.read_parquet(S/"perp.parquet").set_index("ts").close.reindex(b.index).ffill(limit=5); gap = (fut-p)/s; F["perp"] = gap-gap.rolling(60).median(); F["perpday"] = (gap-gap.rolling(1440, min_periods=700).mean())/4; F["perp5"] = gap-gap.shift(5)
    fu = pd.read_parquet(S/"funding.parquet").set_index("ts").funding; k = lambda x: x.reindex(b.index).ffill(limit=180); F["fund"] = k(fu)*1e4; F["fundz"] = k((fu-fu.rolling(168, min_periods=80).mean())/fu.rolling(168, min_periods=80).std())/2
    dv = pd.read_parquet(S/"dvol.parquet").set_index("ts").dvol.reindex(b.index).ffill(limit=180); per = dv/100/np.sqrt(365*1440)*p; F["x_dvol"] = np.log(per/s); F["x_dvolday"] = np.log(per/r.rolling(1440, min_periods=700).std())
    o5, c5 = c.open, c.close; body = c5-o5; F["engulf"] = back(((body > 0) & (body.shift() < 0) & (c5 > o5.shift()) & (body > -body.shift()))*1.-((body < 0) & (body.shift() > 0) & (c5 < o5.shift()) & (-body > body.shift()))*1.); wk = lambda c: ((np.minimum(c.open, c.close)-c.low)-(c.high-np.maximum(c.open, c.close)))/(c.high-c.low).clip(lower=1e-9); F["wick5"], F["wick15"] = back(wk(c)), back(wk(bars[15]))
    for n in (1000, 500): x = (p-(p/n).round()*n)/(s*4); F[f"round{n}"] = x*np.exp(-x*x/2)
    h = ((b.index.values-60)//3600) % 24
    for i in range(24): F[f"h{i}"] = (h == i)*1.
    vr = (p-p.shift(15)).rolling(240).var()/(15*r.rolling(240).var()); F["vr5"], F["vr15"] = (vr-1)*r5, (vr-1)*r15
    end = p[p.index % 900 == 0]; m = sg(end.diff()); F["prev1"], F["prev2"] = back(m), back(m.shift()); F["streak"] = back(m.rolling(4).sum()/4*(m.rolling(4).sum().abs() >= 4))
    for n in (15, 60): t = pd.Series(np.arange(len(p), dtype=float), p.index); F[f"slope{n}"] = p.rolling(n).corr(t)
    for n in (240, 1440): lo, hi = p.rolling(n).min(), p.rolling(n).max(); F[f"pos{n}"] = ((p-lo)/(hi-lo)-.5)*2
    F["twin"] = similar(p, s)
    for k in F.columns.difference(["p", "s", "open"]): F[k] = F[k].replace([np.inf, -np.inf], np.nan).clip(-5, 5)
    return F.astype({k: "float32" for k in F.columns.difference(["p", "s", "open"])})
if __name__ == "__main__":
    import time; t = time.time(); F = build(); F.to_parquet(S/"signals.parquet"); print(F.shape, f"{time.time()-t:.0f}s"); x = F[F.index >= 1765238400]; print(pd.DataFrame(dict(missing=x.isna().mean(), mean=x.mean(), std=x.std())).round(3).to_string())

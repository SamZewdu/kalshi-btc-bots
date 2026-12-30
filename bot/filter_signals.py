"""The signals the filtered Solo bot reads: trends, order flow, futures, options, Ethereum and Solana, once a minute. The sums are the same as in research/signals.py, where the model learned them, so don't change one without the other.
Positive always means "points Up". Everything uses only what was known at the end of the minute."""
import numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
from . import feeds
BINANCE, DERIBIT, DAYS = "https://data-api.binance.vision/api/v3/klines", "https://www.deribit.com/api/v2/public/", 14
CLOSE = [1, 3, 6, 10, 15, 25, 40, 60]
_pool, _have = ThreadPoolExecutor(6), {}      # the past two weeks, kept so each look only asks for the newest minutes

def binance(sym, a, b):
    """Finished minutes from a to b: price, volume, and how much of it was buyers paying the asking price. Each is stamped with its end."""
    out = []
    for t in range(a-60, b-60, 60000): out += feeds._get(BINANCE, symbol=sym, interval="1m", startTime=t*1000, endTime=min(t+60000, b)*1000-1, limit=1000)
    return pd.DataFrame([[r[0]//1000+60, *map(float, (r[1], r[2], r[3], r[4], r[5], r[9]))] for r in out], columns=["ts", "open", "high", "low", "close", "vol", "buy"]).set_index("ts")
def futures(a, b):
    out = []
    for t in range(a-60, b-60, 240000): r = feeds._get(DERIBIT+"get_tradingview_chart_data", instrument_name="BTC-PERPETUAL", start_timestamp=t*1000, end_timestamp=(min(t+240000, b)-60)*1000, resolution=1)["result"]; out += zip(r["ticks"], r["close"])
    return pd.DataFrame([[t//1000+60, float(p)] for t, p in out], columns=["ts", "close"]).set_index("ts")
# Asked up to a minute ago: on 29 Dec 2026 Deribit refused a request that ended right now.
def funding(a, b): return pd.DataFrame([[x["timestamp"]//1000, float(x["interest_8h"])] for x in feeds._get(DERIBIT+"get_funding_rate_history", instrument_name="BTC-PERPETUAL", start_timestamp=(a-7200)*1000, end_timestamp=(b-60)*1000)["result"]], columns=["ts", "funding"]).set_index("ts")
def options(a, b): return pd.DataFrame([[x[0]//1000+3600, float(x[4])] for x in feeds._get(DERIBIT+"get_volatility_index_data", currency="BTC", start_timestamp=(a-10800)*1000, end_timestamp=(b-60)*1000, resolution=3600)["result"]["data"]], columns=["ts", "dvol"]).set_index("ts")
ASK = dict(btc=lambda a, b: binance("BTCUSDT", a, b), eth=lambda a, b: binance("ETHUSDT", a, b), sol=lambda a, b: binance("SOLUSDT", a, b), perp=futures, funding=funding, dvol=options)

def refresh(at):
    """Brings the past two weeks up to the minute that ended at `at`. Raises if a price that matters isn't there yet."""
    first = at-DAYS*86400; asked = {k: _pool.submit(f, max(first, int(_have[k].index[-1])-600) if k in _have else first, at) for k, f in ASK.items()}
    for k, q in asked.items():
        try: new = q.result(timeout=60)
        except Exception:
            if k in ("btc", "eth", "sol") or k not in _have: raise
            continue      # these change slowly: the last ones still count, unless they're too old below
        x = pd.concat([_have[k], new]) if k in _have else new; x = x[~x.index.duplicated(keep="last")].sort_index(); _have[k] = x[(x.index > first) & (x.index <= at)]
    late = [k for k in ("btc", "eth", "sol") if not len(_have[k]) or _have[k].index[-1] != at or len(_have[k]) < DAYS*1440-60]+[k for k, old in (("perp", 300), ("funding", 10800), ("dvol", 10800)) if not len(_have[k]) or at-_have[k].index[-1] > old]
    if late: raise RuntimeError(f"no fresh {', '.join(late)} prices yet")
    return _have

def twins(p, s, charts, after):
    """The last hour's shape against 105,000 moments of 2024: how did Bitcoin move in the 15 minutes after the 200 closest?"""
    v = np.array([(p.iloc[-1]-p.iloc[-1-k])/(s.iloc[-1]*np.sqrt(k)) for k in CLOSE]).clip(-4, 4); d = ((charts-v)**2).sum(1); return float(after[np.argpartition(d, 200)[:200]].mean()*10)

def build(have, charts=None, after=None):
    """All signals for every minute it has. The last row is now."""
    b, e, o = have["btc"], have["eth"], have["sol"]; p = b.close; F = pd.DataFrame(index=b.index); r = p.diff(); s = r.rolling(60).std().clip(lower=p*5e-6); F["s"] = s; F["p"] = p; F["open"] = b.open; f = lambda k: (p-p.shift(k))/(s*np.sqrt(k)); r1, r5, r15 = f(1), f(5), f(15); F["r15"] = r15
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
    fut = have["perp"].close.reindex(b.index).ffill(limit=5); gap = (fut-p)/s; F["perp"] = gap-gap.rolling(60).median(); F["perpday"] = (gap-gap.rolling(1440, min_periods=700).mean())/4; F["perp5"] = gap-gap.shift(5)
    fu = have["funding"].funding; k = lambda x: x.reindex(b.index).ffill(limit=180); F["fund"] = k(fu)*1e4; F["fundz"] = k((fu-fu.rolling(168, min_periods=80).mean())/fu.rolling(168, min_periods=80).std())/2
    dv = have["dvol"].dvol.reindex(b.index).ffill(limit=180); per = dv/100/np.sqrt(365*1440)*p; F["x_dvol"] = np.log(per/s); F["x_dvolday"] = np.log(per/r.rolling(1440, min_periods=700).std())
    o5, c5 = c.open, c.close; body = c5-o5; F["engulf"] = back(((body > 0) & (body.shift() < 0) & (c5 > o5.shift()) & (body > -body.shift()))*1.-((body < 0) & (body.shift() > 0) & (c5 < o5.shift()) & (-body > body.shift()))*1.); wk = lambda c: ((np.minimum(c.open, c.close)-c.low)-(c.high-np.maximum(c.open, c.close)))/(c.high-c.low).clip(lower=1e-9); F["wick5"], F["wick15"] = back(wk(c)), back(wk(bars[15]))
    for n in (1000, 500): x = (p-(p/n).round()*n)/(s*4); F[f"round{n}"] = x*np.exp(-x*x/2)
    h = ((b.index.values-60)//3600) % 24
    for i in range(24): F[f"h{i}"] = (h == i)*1.
    vr = (p-p.shift(15)).rolling(240).var()/(15*r.rolling(240).var()); F["vr5"], F["vr15"] = (vr-1)*r5, (vr-1)*r15
    end = p[p.index % 900 == 0]; m = sg(end.diff()); F["prev1"], F["prev2"] = back(m), back(m.shift()); F["streak"] = back(m.rolling(4).sum()/4*(m.rolling(4).sum().abs() >= 4))
    for n in (15, 60): t = pd.Series(np.arange(len(p), dtype=float), p.index); F[f"slope{n}"] = p.rolling(n).corr(t)
    for n in (240, 1440): lo, hi = p.rolling(n).min(), p.rolling(n).max(); F[f"pos{n}"] = ((p-lo)/(hi-lo)-.5)*2
    F["twin"] = np.nan
    if charts is not None: F.iloc[-1, F.columns.get_loc("twin")] = twins(p, s, charts, after)
    for k in F.columns.difference(["p", "s", "open"]): F[k] = F[k].replace([np.inf, -np.inf], np.nan).clip(-5, 5)
    return F.astype({k: "float32" for k in F.columns.difference(["p", "s", "open"])})

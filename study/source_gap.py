"""Is Kalshi's price really lower than the other sources? Past 12 hours for the exchanges, and the recorded 12 hours of 26-27 Dec for Robinhood and Coinbase.
Kalshi's line is the average of the past minute, so each source is compared twice: with the line as the page shows it at that moment, and fairly,
with the line 30 seconds later, which is the average of the 30 seconds before and after that moment."""
import bisect, concurrent.futures as cf, datetime as dt, pathlib, statistics as st, sys, time, zoneinfo
sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
from bot import feeds
NY = zoneinfo.ZoneInfo("America/New_York"); get = feeds._get
def ticker(c): return dt.datetime.fromtimestamp(c, NY).strftime("KXBTC15M-%y%b%d%H%M-%M").upper()
def kalshi(a, b):
    ends = range(int(a//900*900+900), int(b//900*900+901), 900); out = {}
    def one(c):
        for _ in range(3):
            try: return feeds.kalshi_line(ticker(c), c-900)
            except Exception: time.sleep(1)
        return []
    with cf.ThreadPoolExecutor(4) as x:
        for L in x.map(one, ends): out.update({int(t): p for t, p in L})
    return out
def history(a, b):
    z = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"); steps = lambda n: range(int(a), int(b), n)
    def coinbase(): return [(r[0], r[4]) for s in steps(18000) for r in get("https://api.exchange.coinbase.com/products/BTC-USD/candles", granularity=60, start=z(s), end=z(min(b, s+17940)))]
    def kraken(): return [(r[0], r[4]) for r in next(iter(get("https://api.kraken.com/0/public/OHLC", pair="XBTUSD", interval=1)["result"].values()))]
    def bitstamp(): return [(r["timestamp"], r["close"]) for r in get("https://www.bitstamp.net/api/v2/ohlc/btcusd/", step=60, limit=1000)["data"]["ohlc"]]
    def gemini(): return [(r[0]/1000, r[4]) for r in get("https://api.gemini.com/v2/candles/btcusd/1m")]
    def cryptocom(): return [(r["t"]/1000, r["c"]) for s in steps(18000) for r in get("https://api.crypto.com/exchange/v1/public/get-candlestick", instrument_name="BTC_USD", timeframe="1m", count=300, start_ts=int(s*1000), end_ts=int(min(b, s+18000)*1000))["result"]["data"]]
    def bullish(): return [(int(r["createdAtTimestamp"])/1000, r["close"]) for s in steps(6000) for r in get("https://api.exchange.bullish.com/trading-api/v1/markets/BTCUSD/candle", **{"createdAtDatetime[gte]": z(s), "createdAtDatetime[lte]": z(min(b, s+5940)), "timeBucket": "1m", "_pageSize": 100})]
    out = {}
    def one(f):
        try: return f.__name__, {int(float(t))+60: float(p) for t, p in f()}
        except Exception as e: print("  ", f.__name__, type(e).__name__, str(e)[:120]); return f.__name__, {}
    with cf.ThreadPoolExecutor(6) as x: out = dict(x.map(one, (coinbase, kraken, bitstamp, gemini, cryptocom, bullish)))
    return out
def show(name, src, K):
    """src: {second: price}"""
    fair = [(t, p-K[t+30]) for t, p in src.items() if t+30 in K]; seen = [(t, p-K[t], K[t+30]-K[t-30]) for t, p in src.items() if t in K and t+30 in K and t-30 in K]
    if len(fair) < 30: print(f"{name:10} not enough ({len(fair)})"); return
    up = [d for _, d, m in seen if m > 10]; dn = [d for _, d, m in seen if m < -10]; f = [d for _, d in fair]; s = [d for _, d, _ in seen]
    q = st.quantiles(f, n=10); above = lambda v: sum(d > 0 for d in v)/len(v)
    print(f"{name:10} n {len(f):6} | fair: avg {st.mean(f):+6.2f} mid {st.median(f):+6.2f} (80% between {q[0]:+.0f} and {q[-1]:+.0f}), above Kalshi {above(f):.0%} | on the page: mid {st.median(s):+6.2f}, above {above(s):.0%} | BTC rising: mid {st.median(up):+6.2f} above {above(up):.0%} | falling: mid {st.median(dn):+6.2f} above {above(dn):.0%}")
if __name__ == "__main__":
    now = int(time.time()); a = now-12*3600; K = kalshi(a, now); H = history(a, now); print(f"past 12 hours, {len(K)} seconds of Kalshi's price")
    for k, v in H.items(): show(k, {t: p for t, p in v.items() if t >= a}, K)
    both = [t for t in H["coinbase"] if sum(t in v for v in H.values()) >= 5]; show("average", {t: st.mean(v[t] for v in H.values() if t in v) for t in both}, K)
    rows = [r for l in open("data/live.csv") if len(r := l.rstrip().split(",")) > 3 and r[2] != "error"]; a, b = float(rows[0][1]), float(rows[-1][1]); K = kalshi(a, b); print(f"recorded 26-27 Dec, {len(K)} seconds")
    for k in ("robinhood", "coinbase"): show(k, {round(float(r[1])): float(r[2]) for r in rows if r[0] == k}, K)
    for h in range(0, 12, 3): show(f"rh {h}-{h+3}h", {round(float(r[1])): float(r[2]) for r in rows if r[0] == "robinhood" and a+h*3600 <= float(r[1]) < a+h*3600+10800}, K)

"""Download a longer history into data/long/ (Kalshi 1-minute quotes + traded range, Coinbase, Bitstamp). python study/fetch_long.py [days]"""
import sys, time, threading, pandas as pd
from fetch import get, K, D
L = D/"long"; L.mkdir(exist_ok=True); RATE = 1.3   # requests a second; more than this gets the live bot blocked now and then
def v(c, a, b): x = c[a].get(b + "_dollars", c[a].get(b)); return float(x) if x is not None else None
def markets(start, end):
    rows = []
    for url, p in ((f"{K}/markets", dict(min_close_ts=start + 1, max_close_ts=end)), (f"{K}/historical/markets", {})):
        cur = None
        while True:
            j = get(url, series_ticker="KXBTC15M", limit=1000, **p, **({"cursor": cur} if cur else {})); rows += j["markets"]; cur = j.get("cursor")
            if not cur or not j["markets"] or pd.Timestamp(j["markets"][-1]["close_time"]).timestamp() < start: break
            time.sleep(.2)
    m = pd.DataFrame(rows)[["ticker","close_time","floor_strike","expiration_value","result","volume_fp"]].drop_duplicates("ticker")
    m["close_ts"] = pd.to_datetime(m.close_time, format="ISO8601").map(lambda x: int(x.timestamp()))
    return m[(m.close_ts > start) & (m.close_ts <= end)].sort_values("close_ts").reset_index(drop=True)
def quotes(m):
    out = []
    for i in range(0, len(m), 20):
        b = m.iloc[i:i+20]
        j = get(f"{K}/markets/candlesticks", market_tickers=",".join(b.ticker), start_ts=int(b.close_ts.min()-900), end_ts=int(b.close_ts.max()), period_interval=1)
        for mk in j["markets"]:
            for c in mk["candlesticks"]:
                out.append((mk["market_ticker"], c["end_period_ts"], v(c,"yes_bid","close"), v(c,"yes_ask","close"), v(c,"yes_bid","low"), v(c,"yes_bid","high"),
                            v(c,"yes_ask","low"), v(c,"yes_ask","high"), v(c,"price","low"), v(c,"price","high"), float(c.get("volume_fp") or c.get("volume") or 0)))
        time.sleep(.12)
    q = pd.DataFrame(out, columns=["ticker","ts","bid","ask","bid_low","bid_high","ask_low","ask_high","tr_low","tr_high","vol"])
    q.to_parquet(L/"quotes.parquet"); print("quotes", len(q), q.ticker.nunique(), flush=True)
def fill_old(m, strides=(0,2,1,3)):
    """Kalshi's batch endpoint returns nothing for markets older than about 50 days, so ask for those one at a time (slowly)."""
    from concurrent.futures import ThreadPoolExecutor
    q = pd.read_parquet(L/"quotes.parquet"); todo = m[~m.ticker.isin(q.ticker)]; lock, nxt = threading.Lock(), [time.time()]
    todo = pd.concat([todo.iloc[k::4] for k in strides])      # spread evenly, so a partial download is still a fair sample
    def one(r):
        with lock: nxt[0] = max(nxt[0] + 1/RATE, time.time()); w = nxt[0] - time.time()
        time.sleep(max(0, w))
        try: j = get(f"{K}/historical/markets/{r.ticker}/candlesticks", start_ts=r.close_ts-900, end_ts=r.close_ts, period_interval=1)
        except Exception: return []
        return [(r.ticker, c["end_period_ts"], v(c,"yes_bid","close"), v(c,"yes_ask","close"), v(c,"yes_bid","low"), v(c,"yes_bid","high"), v(c,"yes_ask","low"), v(c,"yes_ask","high"),
                 v(c,"price","low"), v(c,"price","high"), float(c.get("volume_fp") or c.get("volume") or 0)) for c in j["candlesticks"]]
    P = L/"parts"; P.mkdir(exist_ok=True); done = {t for f in P.glob("*.parquet") for t in pd.read_parquet(f, columns=["ticker"]).ticker}; todo = todo[~todo.ticker.isin(done)]
    with ThreadPoolExecutor(6) as ex:
        for i in range(0, len(todo), 500):
            rows = [x for part in ex.map(one, todo.iloc[i:i+500].itertuples()) for x in part]
            pd.DataFrame(rows, columns=q.columns).to_parquet(P/f"{int(time.time())}.parquet"); print("saved", min(i + 500, len(todo)), "of", len(todo), flush=True)
    q = pd.concat([q] + [pd.read_parquet(f) for f in sorted(P.glob("*.parquet"))]).drop_duplicates(["ticker","ts"]); q.to_parquet(L/"tmp.parquet"); (L/"tmp.parquet").rename(L/"quotes.parquet")
    print("quotes after filling", len(q), q.ticker.nunique(), "of", len(m), flush=True)
def coinbase(start, end):
    cb = []
    for t in range(start - 7200, end, 300*60):
        cb += [(c[0]+60, c[4]) for c in get("https://api.exchange.coinbase.com/products/BTC-USD/candles", granularity=60, start=t, end=min(t+299*60, end))]
        time.sleep(.12)
    pd.DataFrame(cb, columns=["ts","coinbase"]).drop_duplicates("ts").sort_values("ts").to_parquet(L/"coinbase.parquet"); print("coinbase", len(cb), flush=True)
def bitstamp(start, end):
    bs = []
    for t in range(start - 7200, end, 1000*60):
        bs += [(int(c["timestamp"])+60, float(c["close"])) for c in get("https://www.bitstamp.net/api/v2/ohlc/btcusd/", step=60, limit=1000, start=t)["data"]["ohlc"]]
        time.sleep(.2)
    pd.DataFrame(bs, columns=["ts","bitstamp"]).drop_duplicates("ts").sort_values("ts").to_parquet(L/"bitstamp.parquet"); print("bitstamp", len(bs), flush=True)
if __name__ == "__main__":
    end = int(time.time()) // 900 * 900 - 900; start = end - (int(sys.argv[1]) if len(sys.argv) > 1 else 180) * 86400
    ts = [threading.Thread(target=f, args=(start, end)) for f in (coinbase, bitstamp)]; [t.start() for t in ts]
    m = markets(start, end); m.to_parquet(L/"markets.parquet"); print("markets", len(m), m.close_time.min(), m.close_time.max(), m.result.value_counts().to_dict(), flush=True)
    quotes(m); [t.join() for t in ts]; fill_old(m)

"""Download one month of public data. No login needed. Re-run any time: python study/fetch.py [days]"""
import sys, time, pathlib, requests, pandas as pd
D = pathlib.Path(__file__).parent.parent / "data"; D.mkdir(exist_ok=True)
K = "https://api.elections.kalshi.com/trade-api/v2"
RH = "https://api.robinhood.com/marketdata/forex/historicals/3d961844-d360-45fc-989b-f6fca761d511/"
s = requests.Session()

def get(url, **p):
    for i in range(7):
        r = s.get(url, params=p, timeout=30)
        if r.status_code == 200: return r.json()
        time.sleep(1.5 * 2**i if r.status_code == 429 else 2)
    r.raise_for_status(); raise RuntimeError(url)

def main(days):
    end = int(time.time()) // 900 * 900
    start = end - days * 86400
    # --- Kalshi markets
    rows, cur = [], None
    while True:
        p = dict(series_ticker="KXBTC15M", limit=1000, min_close_ts=start + 1, max_close_ts=end)
        if cur: p["cursor"] = cur
        j = get(f"{K}/markets", **p); rows += j["markets"]; cur = j.get("cursor")
        if not cur or not j["markets"]: break
        time.sleep(.2)
    m = pd.DataFrame(rows)[["ticker","open_time","close_time","floor_strike","expiration_value","result","volume_fp","status"]]
    m["close_ts"] = pd.to_datetime(m.close_time).map(lambda x: int(x.timestamp()))
    m.to_parquet(D/"markets.parquet"); print("markets", len(m), m.result.value_counts().to_dict())
    # --- Kalshi 1-minute quotes (batched)
    out = []
    m = m.sort_values("close_ts").reset_index(drop=True)
    for i in range(0, len(m), 20):
        b = m.iloc[i:i+20]
        j = get(f"{K}/markets/candlesticks", market_tickers=",".join(b.ticker), start_ts=int(b.close_ts.min()-900),
                end_ts=int(b.close_ts.max()), period_interval=1)
        for mk in j["markets"]:
            for c in mk["candlesticks"]:
                out.append((mk.get("market_ticker") or mk.get("ticker"), c["end_period_ts"], c["yes_bid"]["close_dollars"], c["yes_ask"]["close_dollars"],
                            c["yes_bid"]["low_dollars"], c["yes_ask"]["high_dollars"], c["volume_fp"]))
        time.sleep(.25)
    q = pd.DataFrame(out, columns=["ticker","ts","bid","ask","bid_low","ask_high","vol"])
    q[["bid","ask","bid_low","ask_high","vol"]] = q[["bid","ask","bid_low","ask_high","vol"]].astype(float)
    q.to_parquet(D/"quotes.parquet"); print("quotes", len(q), q.ticker.nunique())
    # --- Coinbase + Bitstamp 1-minute closes (ts = END of the minute)
    cb = []
    for t in range(start - 7200, end, 300*60):
        cb += [(c[0]+60, c[4]) for c in get("https://api.exchange.coinbase.com/products/BTC-USD/candles", granularity=60, start=t, end=min(t+299*60, end))]
        time.sleep(.15)
    pd.DataFrame(cb, columns=["ts","coinbase"]).drop_duplicates("ts").sort_values("ts").to_parquet(D/"coinbase.parquet"); print("coinbase", len(cb))
    bs = []
    for t in range(start - 7200, end, 1000*60):
        bs += [(int(c["timestamp"])+60, float(c["close"])) for c in get("https://www.bitstamp.net/api/v2/ohlc/btcusd/", step=60, limit=1000, start=t)["data"]["ohlc"]]
        time.sleep(.2)
    pd.DataFrame(bs, columns=["ts","bitstamp"]).drop_duplicates("ts").sort_values("ts").to_parquet(D/"bitstamp.parquet"); print("bitstamp", len(bs))
    # --- Robinhood: only as much history as Robinhood keeps at each resolution
    for iv, span, sec in [("15second","hour",15),("minute","day",60),("5minute","week",300),("hour","month",3600)]:
        d = pd.DataFrame(get(RH, interval=iv, span=span, bounds="24_7")["data_points"])
        d["ts"] = pd.to_datetime(d.begins_at).map(lambda x: int(x.timestamp())) + sec
        d["robinhood"] = d.close_price.astype(float); d["rh_open"] = d.open_price.astype(float)
        f = D/f"robinhood_{iv}.parquet"; d = d[["ts","robinhood","rh_open","interpolated"]]
        if f.exists(): d = pd.concat([pd.read_parquet(f), d]).drop_duplicates("ts", keep="last").sort_values("ts")
        d.to_parquet(f); print("robinhood", iv, len(d))

if __name__ == "__main__": main(int(sys.argv[1]) if len(sys.argv) > 1 else 30)

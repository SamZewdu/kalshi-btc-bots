"""Minute-by-minute public market data for the wider signal search, since January 2024, into data/research/signals/. No account, no key. Safe to run again: finished files are skipped.

  uv run --no-sync --offline python research/fetch_signals.py

Binance (its public data address): Bitcoin, Ethereum and Solana prices, volume, and how much of it was buyers paying the asking price.
Deribit: Bitcoin futures price, funding rate, and the volatility that Bitcoin options imply.
Every row is stamped with the END of its minute, the moment it is known, like the project's Coinbase prices."""
import json, sys, time, urllib.request, numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
OUT = Path("data/research/signals"); A, B = 1704067200, 1798516800      # 1 Jan 2024 to 29 Dec 2026 04:00 UTC

def get(url):
    for i in range(7):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=25) as r: return json.load(r)
        except Exception as e:
            if i == 6: raise
            time.sleep(2**i)

def many(f, step, workers):
    with ThreadPoolExecutor(workers) as ex: return [x for part in ex.map(f, range(A, B, step)) for x in part]

def binance(sym):
    f = lambda t: get(f"https://data-api.binance.vision/api/v3/klines?symbol={sym}&interval=1m&startTime={t*1000}&endTime={min(t+60000, B)*1000-1}&limit=1000")
    d = pd.DataFrame(many(f, 60000, 5)).iloc[:, [0, 1, 2, 3, 4, 5, 8, 9]]; d.columns = ["ts", "open", "high", "low", "close", "vol", "trades", "buy"]; return d
def perp():
    def f(t):
        r = get(f"https://www.deribit.com/api/v2/public/get_tradingview_chart_data?instrument_name=BTC-PERPETUAL&start_timestamp={t*1000}&end_timestamp={(min(t+240000, B)-60)*1000}&resolution=1")["result"]; return list(zip(r["ticks"], r["close"], r["cost"]))
    return pd.DataFrame(many(f, 240000, 3), columns=["ts", "close", "usd"])
def dvol():
    f = lambda t: [x[:1]+x[4:] for x in get(f"https://www.deribit.com/api/v2/public/get_volatility_index_data?currency=BTC&start_timestamp={t*1000}&end_timestamp={(min(t+1800000, B)-3600)*1000}&resolution=3600")["result"]["data"]]      # by the hour: minutes only go back to June 2026
    return pd.DataFrame(many(f, 1800000, 3), columns=["ts", "dvol"])
def funding():
    f = lambda t: [(x["timestamp"]-60000, x["interest_8h"]) for x in get(f"https://www.deribit.com/api/v2/public/get_funding_rate_history?instrument_name=BTC-PERPETUAL&start_timestamp={t*1000}&end_timestamp={min(t+1800000, B)*1000}")["result"]]
    return pd.DataFrame(many(f, 1800000, 3), columns=["ts", "funding"])
JOBS = dict(btc=lambda: binance("BTCUSDT"), eth=lambda: binance("ETHUSDT"), sol=lambda: binance("SOLUSDT"), perp=perp, dvol=dvol, funding=funding)
def job(k):
    p = OUT/f"{k}.parquet"
    if p.exists(): return
    t = time.time(); d = JOBS[k]().astype(float); d["ts"] = (d.ts//1000+(3600 if k == "dvol" else 60)).astype(int); d = d.drop_duplicates("ts").sort_values("ts"); d.to_parquet(p); n = (d.ts.max()-d.ts.min())//60+1; print(k, len(d), f"rows, {n-len(d)} minutes missing," if k not in ("funding", "dvol") else "rows,", pd.to_datetime(d.ts.min(), unit="s"), pd.to_datetime(d.ts.max(), unit="s"), f"{time.time()-t:.0f}s", flush=True)
if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for k in sys.argv[1:] or JOBS: job(k)

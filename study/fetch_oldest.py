"""Download every market from the first one (10 Dec 2025) to 31 Mar 2026 into data/oldest/. No search or check has ever used them. Run from the project folder: uv run python study/fetch_oldest.py
To save time it only gets Kalshi's prices for markets where BTC was at least 0.9 normal moves from the target with 11, 10, 9 or 8 minutes left. The Solo bot needs 1, so it can't bet in the others.
Slow on purpose, because Kalshi's limit is shared with the live bot. Safe to stop and start again."""
import sys, numpy as np, pandas as pd; sys.path[:0] = ["study"]
import fetch_long as f
from fetch import D
f.L = D/"oldest"; f.L.mkdir(exist_ok=True); start, end = (int(pd.Timestamp(x, tz="UTC").timestamp()) for x in ("2025-12-10", "2026-04-01"))
def possible(m):
    c = pd.read_parquet(f.L/"coinbase.parquet").set_index("ts").coinbase; vol = np.log(c).diff().rolling(60, min_periods=30).std(); far = np.zeros(len(m))
    for left in (11, 10, 9, 8): ts = m.close_ts-60*left; px = ts.map(c); far = np.fmax(far, ((px-m.floor_strike).abs()/(ts.map(vol)*px*np.sqrt(left))).values)
    return m[far >= .9]
if __name__ == "__main__":
    if not (f.L/"coinbase.parquet").exists(): f.coinbase(start, end)
    if not (f.L/"bitstamp.parquet").exists(): f.bitstamp(start, end)
    if not (f.L/"markets.parquet").exists(): f.markets(start, end).to_parquet(f.L/"markets.parquet")
    if not (f.L/"quotes.parquet").exists(): pd.read_parquet(D/"long"/"quotes.parquet").iloc[:0].to_parquet(f.L/"quotes.parquet")
    m = pd.read_parquet(f.L/"markets.parquet"); p = possible(m); print(len(m), "markets,", len(p), "where the rule could bet", flush=True); f.fill_old(p)

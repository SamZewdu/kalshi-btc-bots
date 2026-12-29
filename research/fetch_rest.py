"""Download Kalshi's prices for the December 2025 to March 2026 markets nobody has looked at yet, into data/research/oldest/.
study/fetch_oldest.py only got the ones where the Solo bot could bet, which is a lopsided sample for testing predictions. This gets the rest.
Slow on purpose, because Kalshi's limit is shared with the live bots. Safe to stop and start again. Run from the project folder: uv run --no-sync python research/fetch_rest.py"""
import sys, shutil, pandas as pd; sys.path[:0] = ["study"]
import fetch_long as f
from fetch import D
if __name__ == "__main__":
    old, f.L = D/"oldest", D/"research"/"oldest"; f.L.mkdir(parents=True, exist_ok=True); have = set(pd.read_parquet(old/"quotes.parquet", columns=["ticker"]).ticker)
    for k in ("coinbase", "bitstamp"):
        if not (f.L/f"{k}.parquet").exists(): shutil.copy(old/f"{k}.parquet", f.L/f"{k}.parquet")
    m = pd.read_parquet(old/"markets.parquet"); m = m[m.result.isin(["yes", "no"])]; m.to_parquet(f.L/"markets.parquet")
    if not (f.L/"quotes.parquet").exists(): pd.read_parquet(old/"quotes.parquet").to_parquet(f.L/"quotes.parquet")
    print(len(m), "markets,", len(have), "already here", flush=True); f.fill_old(m)

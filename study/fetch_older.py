"""Download 1 Apr to 29 Jun 2026 into data/older/: markets no search or check has ever used, kept for one final test. Run from the project folder: uv run python study/fetch_older.py
Slow on purpose, because Kalshi's limit is shared with the live bot. Safe to stop and start again."""
import sys, threading, pandas as pd; sys.path[:0] = ["study"]
import fetch_long as f
from fetch import D
f.L = D/"older"; f.L.mkdir(exist_ok=True); start, end = (int(pd.Timestamp(x, tz="UTC").timestamp()) for x in ("2026-04-01", "2026-06-29"))
if __name__ == "__main__":
    if not (f.L/"coinbase.parquet").exists(): f.coinbase(start, end)
    if not (f.L/"bitstamp.parquet").exists(): f.bitstamp(start, end)
    if not (f.L/"markets.parquet").exists(): f.markets(start, end).to_parquet(f.L/"markets.parquet")
    if not (f.L/"quotes.parquet").exists(): pd.read_parquet(D/"long"/"quotes.parquet").iloc[:0].to_parquet(f.L/"quotes.parquet")
    f.fill_old(pd.read_parquet(f.L/"markets.parquet"))

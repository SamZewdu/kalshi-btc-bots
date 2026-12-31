"""Kalshi's own line second by second, and every real trade in the last 75 seconds, for past Bitcoin markets. Continues where it stopped.
Run: uv run --no-sync python study/last_minute_fetch.py [first day, 2026-11-26] [folder]"""
import sys, time, json, threading, pathlib, requests, pandas as pd, concurrent.futures as cf
K = "https://api.elections.kalshi.com/trade-api/v2"; F = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "data/last_minute"); F.mkdir(parents=True, exist_ok=True); STOP = time.time()+float(sys.argv[3] if len(sys.argv) > 3 else 1e9)
lock, gap, nxt = threading.Lock(), [.27], [0]      # Kalshi allows about four of these a second
s = requests.Session()
def get(p, **q):
    for n in range(12):
        with lock: t = max(time.time(), nxt[0]); nxt[0] = t+gap[0]
        time.sleep(max(0, t-time.time()))
        try: r = s.get(K+p, params=q, timeout=15)
        except requests.RequestException: time.sleep(1); continue
        if r.status_code == 200: return r.json()
        if r.status_code == 429:
            with lock: nxt[0] = max(nxt[0], time.time()+float(r.headers.get("x-ratelimit-reset", 1)))
            continue
        r.raise_for_status()
    raise RuntimeError(p)
t0 = int(pd.Timestamp(sys.argv[1] if len(sys.argv) > 1 else "2026-11-26", tz="UTC").timestamp()); mf = F/"markets.parquet"
if not mf.exists():
    rows, cur = [], None
    while True:
        j = get("/markets", series_ticker="KXBTC15M", limit=1000, min_close_ts=t0, max_close_ts=int(time.time())-600, **({"cursor": cur} if cur else {})); rows += j["markets"]; cur = j.get("cursor")
        if not cur or not j["markets"]: break
    m = pd.DataFrame(rows)[["ticker", "event_ticker", "close_time", "floor_strike", "expiration_value", "result"]]; m = m[m.result.isin(["yes", "no"])].drop_duplicates("ticker"); m["close_ts"] = pd.to_datetime(m.close_time, format="ISO8601").map(lambda x: int(x.timestamp())); m.sort_values("close_ts").to_parquet(mf)
m = pd.read_parquet(mf)
def one(r):
    f = F/f"{r.ticker}.json"
    if f.exists() or time.time() > STOP: return
    x = get(f"/live_data/events/{r.event_ticker}")["live_data"]["details"]["timeseries"]; tr, cur = [], None
    while True:
        j = get("/markets/trades", ticker=r.ticker, limit=1000, min_ts=r.close_ts-75, max_ts=r.close_ts+1, **({"cursor": cur} if cur else {})); tr += [(t["created_time"], t["yes_price_dollars"], t["count_fp"], t["taker_outcome_side"]) for t in j["trades"]]; cur = j.get("cursor")
        if not cur or not j["trades"]: break
    f.write_text(json.dumps(dict(line=[(int(p["t"]//1000), p["v"]) for p in x], trades=tr)))
def safe(r):
    try: one(r)
    except Exception as e: print(r.ticker, type(e).__name__, str(e)[:80], flush=True)
with cf.ThreadPoolExecutor(8) as x: list(x.map(safe, list(m.sample(frac=1, random_state=0).itertuples())))      # in a random order, so any part of it is a fair sample
print(len(list(F.glob("KX*.json"))), "of", len(m), "markets")

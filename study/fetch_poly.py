"""Every past trade on Polymarket's Bitcoin 15-minute markets, with the public wallet that made it. Open data, no login. Run: uv run python study/fetch_poly.py FIRST_DAY LAST_DAY (UTC)
One file a day in data/poly/. A day that is already there is skipped, so it can be stopped and started."""
import sys, time, threading, datetime as dt, pandas as pd, requests
from concurrent.futures import ThreadPoolExecutor
from common import D
OUT = D/"poly"; local = threading.local(); lock = threading.Lock(); clock = dict(next=0., gap=1/18, slow=0)      # at most 18 requests a second. Polymarket allows 30 for trades
def turn():
    with lock: clock["next"] = max(clock["next"]+clock["gap"], time.time()); w = clock["next"]-time.time()
    time.sleep(max(0, w))
def get(url, **p):
    s = local.__dict__.setdefault("s", requests.Session()); said = ""
    for n in range(25):
        turn()
        try: r = s.get(url, params=p, timeout=30)
        except requests.RequestException as e: said = type(e).__name__; time.sleep(min(30, 2*n+1)); continue
        if r.status_code == 429 or r.status_code >= 500:      # everyone waits, and it goes slower from then on
            said = r.status_code; wait = float(r.headers.get("Retry-After") or min(30, 3*n+2))
            with lock: clock["slow"] += 1; clock["next"] = max(clock["next"], time.time()+wait); clock["gap"] = min(1/5, clock["gap"]*1.05)
            continue
        r.raise_for_status(); return r.json()
    raise RuntimeError(f"gave up, last answer {said}: {url} {p}")
def market(start):
    """(market row, trades) for the market that opened at `start`."""
    m = get("https://gamma-api.polymarket.com/markets", slug=f"btc-updown-15m-{start}", closed="true")
    if not m: return None, []
    m = m[0]; import json; rows, cur = [], None; won = json.loads(m["outcomePrices"])
    while True:
        d = get("https://data-api.polymarket.com/v2/trades", condition=m["conditionId"], limit=1000, taker_only="false", **({"cursor": cur} if cur else {}))
        rows += [(start, x["timestamp"], x["proxy_wallet"], x["outcome"] == "Up", x["side"] == "BUY", x["size"], x["price"], x.get("name") or x.get("pseudonym") or "") for x in d["data"]]
        cur = d["pagination"]["next_cursor"]
        if not cur: break
    return dict(start=start, up_won=float(won[0]) == 1, fees=m.get("feesEnabled"), volume=m.get("volumeNum"), text=m["description"][:200]), rows
if __name__ == "__main__":
    OUT.mkdir(exist_ok=True); a, b = (dt.datetime.fromisoformat(x).replace(tzinfo=dt.timezone.utc) for x in sys.argv[1:3])
    with ThreadPoolExecutor(16) as pool:
        while b >= a:      # newest first
            f = OUT/f"{b:%Y-%m-%d}.parquet"
            if not f.exists():
                t = time.time(); got = list(pool.map(market, [int(b.timestamp())+900*i for i in range(96)])); rows = [r for _, x in got for r in x]
                d = pd.DataFrame(rows, columns=["start", "ts", "wallet", "up", "buy", "size", "price", "name"]); pd.DataFrame([m for m, _ in got if m]).to_parquet(OUT/f"m_{b:%Y-%m-%d}.parquet")
                for c in ("wallet", "name"): d[c] = d[c].astype("category")
                d.to_parquet(f); print(f.stem, sum(m is not None for m, _ in got), "markets", len(d), "trades", round(time.time()-t), "s, told to slow down", clock["slow"], "times", flush=True)
            b -= dt.timedelta(1)

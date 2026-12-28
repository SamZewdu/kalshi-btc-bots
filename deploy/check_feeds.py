"""Do the prices load from this computer? Some sites block cloud servers. Run: python -m deploy.check_feeds"""
import sys, time
from concurrent.futures import ThreadPoolExecutor
from bot import feeds

def check(name, look, must):
    try: t = time.time(); x = look(); return must, name, bool(x), f"{time.time()-t:.1f}s"
    except Exception as e: return must, name, False, f"{type(e).__name__} {getattr(getattr(e, 'response', None), 'status_code', '')}".strip()

def kalshi():
    m = feeds.open_market()
    return feeds.book(m["ticker"]) and feeds.kalshi_line(m["ticker"], 0) if m else feeds._get(f"{feeds.KALSHI}/exchange/status")

def main():
    jobs = [("Kalshi", kalshi, True), ("Robinhood", feeds.robinhood, True), ("Coinbase", feeds.coinbase, True), ("Coinbase history", feeds.minutes, True), ("Coinbase trades", feeds.trades, False)]+[(x[0], lambda k=k: feeds.source(k), False) for k, x in feeds.SOURCES.items()]
    with ThreadPoolExecutor(len(jobs)) as pool: out = list(pool.map(lambda j: check(*j), jobs))
    for must, name, ok, how in out: print(f"{'ok     ' if ok else 'BLOCKED' if must else 'missing'} {name} ({how})")
    sys.exit(any(must and not ok for must, _, ok, _ in out))

if __name__ == "__main__": main()

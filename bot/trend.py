"""Lines many traders look at, for the page's graph only: the past hour's high and low, the 9 and 21 minute averages, and VWAP. No bot uses them.
All from Coinbase's 1-minute candles, which it asks for in its own loop, so it can't hold up the bots."""
import threading, time
from . import feeds
URL, DAY, KEEP = "https://api.exchange.coinbase.com/products/BTC-USD/candles", 86400, 2*3600      # KEEP: enough for an hour's high and for 21 minutes before a market starts
OLD, _rows, _lock = 180, {}, threading.Lock()      # {start of the minute: (low, high, close, BTC traded)}

def day(now): return int(now//DAY*DAY)      # VWAP starts again at midnight UTC, where most Bitcoin charts start their day

def load(now):
    """Gets the minutes it doesn't have yet. The last two are asked for again, because they were still going."""
    first = min(day(now), int((now-KEEP)//60*60)); a = max(first, max(_rows, default=first)-60); new = {}
    while a <= now:
        b = min(a+290*60, int(now)+60)
        for t, low, high, _, close, size in feeds._get(URL, granularity=60, start=a, end=b): new[int(t)] = (float(low), float(high), float(close), float(size))
        a = b
    with _lock:
        _rows.update(new)
        for t in [t for t in _rows if t < first]: del _rows[t]

def lines(rows, close, price, now):
    """rows: [(start, low, high, close, size)], oldest first. -> what the graph draws for the market that ends at `close`, or None without fresh candles. `price` is Coinbase's price now."""
    rows = [r for r in rows if r[0] <= now]
    if not rows or not price or now-rows[-1][0] > OLD: return None
    done = [r for r in rows if r[0]+60 <= now]; hour = [r for r in rows if r[0]+60 > now-3600]; begin = close-900
    def mean(n, t): c = [r[3] for r in done if r[0]+60 <= t][-n:]; return sum(c)/n if len(c) == n else None
    def live(n):      # the minute still going takes the oldest one's place bit by bit, so the line doesn't jump when a minute starts
        c, part = [r[3] for r in done][-n:], min(1, (now-done[-1][0]-60)/60) if done else 0; return (sum(c)+(price-c[0])*part)/n if len(c) == n else None
    def vwap(rs): v = sum(r[4] for r in rs); return sum((r[1]+r[2]+r[3])/3*r[4] for r in rs)/v if v else None
    times = [begin+60*i for i in range(16) if begin+60*i <= now-1]; start = day(now); keep = lambda f: [[round(t, 1), round(v, 2)] for t, v in f if v is not None]
    return dict(high=round(max(price, *(r[2] for r in hour)), 2), low=round(min(price, *(r[1] for r in hour)), 2), vwap_from=start,
                fast=keep([(t, mean(9, t)) for t in times]+[(now, live(9))]), slow=keep([(t, mean(21, t)) for t in times]+[(now, live(21))]),
                vwap=keep([(t, vwap([r for r in rows if start <= r[0] and r[0]+60 <= t])) for t in times]+[(now, vwap([r for r in rows if start <= r[0]]))]))

def known(m, now):
    """For the page: the lines right now."""
    if not m or not m.get("coinbase") or now-m["coinbase"][-1][0] > 60: return None
    with _lock: rows = [(t, *r) for t, r in sorted(_rows.items())]
    return lines(rows, m["close"], m["coinbase"][-1][1], now)

def follow(looked):
    """Every 15 seconds while a page is open, otherwise once a minute."""
    while True:
        rest = 0
        try: load(time.time())
        except Exception as e: rest = feeds.told_to_wait(e) or 30
        until = time.time()+(rest or 60)
        while time.time() < until and (rest or time.time()-looked() > 20 or until-time.time() > 45): time.sleep(1)

def start(looked): threading.Thread(target=follow, args=(looked,), daemon=True).start()

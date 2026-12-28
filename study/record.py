"""Record live second-by-second prices, to see who moves first. python study/record.py [minutes]"""
import csv, sys, time, threading, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent)); from bot import feeds
end = time.time() + 60*float(sys.argv[1] if len(sys.argv) > 1 else 30)
f = open(pathlib.Path(__file__).parent.parent/"data"/"live.csv", "a", newline=""); w = csv.writer(f); lock = threading.Lock()
def loop(name, fn, every):
    while time.time() < end:
        t = time.time()
        try: row = fn()
        except Exception as e: row = ("error", type(e).__name__)
        with lock: w.writerow([name, round(time.time(),3), *row]); f.flush()
        time.sleep(max(0, every - (time.time()-t)))
cur = None
def kal():
    """Uses the order book. The market list's prices can be over 10 seconds old, which would fake a Robinhood lead."""
    global cur
    if cur is None or time.time() >= cur["close_ts"]: cur = feeds.open_market()
    if not cur: return ("none",)
    b = feeds.book(cur["ticker"]); u, d = b["up"][0], b["down"][0]
    return (cur["ticker"], cur["target"], cur["close_ts"], round(1 - d[0], 4), u[0], d[1], u[1])   # bid, ask, sizes
T = [threading.Thread(target=loop, args=a) for a in (("robinhood", feeds.robinhood, 1), ("coinbase", feeds.coinbase, 1), ("kalshi", kal, 1))]
[t.start() for t in T]; [t.join() for t in T]

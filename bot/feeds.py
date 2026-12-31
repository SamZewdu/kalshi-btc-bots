"""Live prices. Read-only public endpoints: nothing here logs in or can place an order."""
import datetime as dt, email.utils, math, statistics, time, requests
from concurrent.futures import ThreadPoolExecutor, wait
KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
RH_QUOTE = "https://api.robinhood.com/marketdata/forex/quotes/3d961844-d360-45fc-989b-f6fca761d511/"
COINBASE = "https://api.exchange.coinbase.com/products/BTC-USD/ticker"
_s = requests.Session()

def _get(url, **p):
    try: r = _s.get(url, params=p, timeout=5)
    except requests.ConnectionError: r = _s.get(url, params=p, timeout=5)      # the first call after the Mac sleeps finds a dead connection, so try once more
    r.raise_for_status(); return r.json()

def iso(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()

def robinhood():
    """(price, time of quote). Price is Robinhood's mark, the number shown on the chart."""
    j = _get(RH_QUOTE); return float(j["mark_price"]), iso(j["updated_at"])

def coinbase():
    j = _get(COINBASE); x = _seen["coinbase"] = float(j["price"]), iso(j["time"]); return x

_seen, _rest, _asking, _pool = {}, {}, {}, ThreadPoolExecutor(7)      # each exchange's latest (price, time), when it may be asked again, and the questions still open

# The exchanges whose order books make up Kalshi's Bitcoin price, from CF Benchmarks' list of 24 Aug 2026. Coinbase is the seventh.
_mid = lambda bid, ask: (float(bid)+float(ask))/2
class Stuck(Exception): """The exchange answers, but with an old price."""
def _dated(j):
    """Bullish says when its offers were last updated. On 28 Dec 2026 it sent the same ones for 29 minutes."""
    if time.time()-float(j.get("timestamp", time.time()*1000))/1000 > 15: raise Stuck("its offers are old")
    return True
_same = {}      # each exchange's price now, since when, and Coinbase's price at that moment
def moving(key, p):
    """Raises Stuck if this price hasn't changed for 45 seconds while Coinbase moved $30 or more. In a quiet market a price can stand still for over a minute, and that's fine."""
    now, cb = time.time(), _seen.get("coinbase", (None, 0)); cb = cb[0] if now-cb[1] < 30 else None; was = _same.get(key)
    if not was or was[0] != p or was[2] is None: _same[key] = p, now if not was or was[0] != p else was[1], cb
    elif cb and now-was[1] > 45 and abs(cb-was[2]) >= 30: raise Stuck("its price stopped moving")
SOURCES = {"kraken": ("Kraken", "https://api.kraken.com/0/public/Ticker?pair=XBTUSD", lambda j: _mid(*(next(iter(j["result"].values()))[k][0] for k in "ba"))),
           "bitstamp": ("Bitstamp", "https://www.bitstamp.net/api/v2/ticker/btcusd/", lambda j: _mid(j["bid"], j["ask"])),
           "gemini": ("Gemini", "https://api.gemini.com/v1/pubticker/btcusd", lambda j: _mid(j["bid"], j["ask"])),
           "cryptocom": ("Crypto.com", "https://api.crypto.com/exchange/v1/public/get-tickers?instrument_name=BTC_USD", lambda j: _mid(j["result"]["data"][0]["b"], j["result"]["data"][0]["k"])),
           "bullish": ("Bullish", "https://api.exchange.bullish.com/trading-api/v1/markets/BTCUSD/orderbook/hybrid?depth=1", lambda j: _dated(j) and _mid(j["bids"][0]["price"], j["asks"][0]["price"])),      # not /tick: on 28 Dec 2026 its best offers were often stuck about $150 off
           "lmax": ("LMAX Digital", "https://public-data-api.london-digital.lmax.com/v1/orderbook/btc-usd", lambda j: _mid(j["bids"][0]["price"], j["asks"][0]["price"]))}

def source(key):
    """One exchange's price now: halfway between its best buy and sell offers."""
    _, url, price = SOURCES[key]
    try: p = price(_get(url)); moving(key, p)
    except Exception as e:
        _rest[key] = time.time()+told_to_wait(e)
        if isinstance(e, Stuck): _seen.pop(key, None)      # so the middle price stops using it at once
        raise
    _seen[key] = p, time.time(); return p

def told_to_wait(e):
    """Seconds an exchange asked us to stay away, or 0."""
    r = getattr(e, "response", None)
    if r is None or r.status_code != 429: return 0
    try: return max(5, min(900, int(r.headers.get("Retry-After", 60))))
    except ValueError: return 60

def middle(ask=True):
    """The middle price of the exchanges behind Kalshi's price: (price, time of the oldest one used). One stuck or odd exchange can't move it much.
    Needs at least 5 of the 7, none older than 5 seconds, or it gives (None, 0). Prices the dashboard just fetched are used again, so nobody is asked twice."""
    keys, now = ["coinbase", *SOURCES], time.time()
    if ask:
        for k in keys:
            if now-_seen.get(k, (0, 0))[1] > 3 and now >= _rest.get(k, 0) and (k not in _asking or _asking[k].done()): _asking[k] = _pool.submit(coinbase) if k == "coinbase" else _pool.submit(source, k)
        wait([f for f in _asking.values() if not f.done()], timeout=1.5)      # a slow exchange is left out, not waited for
    now = time.time(); x = [_seen[k] for k in keys if k in _seen and now-_seen[k][1] <= 5]
    return (round(statistics.median(p for p, _ in x), 2), min(t for _, t in x)) if len(x) >= 5 else (None, 0)

def source_history(key, a, b):
    """That exchange's own price at the end of each minute from a to b. LMAX Digital doesn't publish one."""
    z = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    if key == "kraken": x = [(r[0], r[4]) for r in next(iter(_get("https://api.kraken.com/0/public/OHLC", pair="XBTUSD", interval=1, since=int(a)-120)["result"].values()))]
    elif key == "bitstamp": x = [(r["timestamp"], r["close"]) for r in _get("https://www.bitstamp.net/api/v2/ohlc/btcusd/", step=60, limit=18)["data"]["ohlc"]]
    elif key == "gemini": x = [(r[0]/1000, r[4]) for r in _get("https://api.gemini.com/v2/candles/btcusd/1m")]
    elif key == "cryptocom": x = [(r["t"]/1000, r["c"]) for r in _get("https://api.crypto.com/exchange/v1/public/get-candlestick", instrument_name="BTC_USD", timeframe="1m", count=18)["result"]["data"]]
    elif key == "bullish": x = [(int(r["createdAtTimestamp"])/1000, r["close"]) for r in _get("https://api.exchange.bullish.com/trading-api/v1/markets/BTCUSD/candle", **{"createdAtDatetime[gte]": z(a-60), "createdAtDatetime[lte]": z(b), "timeBucket": "1m"})]
    else: x = []
    return sorted([float(t)+60, float(p)] for t, p in x if a <= float(t)+60 <= b)

def kalshi_line(ticker, since):
    """BTC as Kalshi's own chart shows it: [time, price] for every second. Each point is the average of the past 60 seconds of the CF Benchmarks price, and the last one before the close decides the bet."""
    j = _get(f"{KALSHI}/live_data/events/{ticker.rsplit('-', 1)[0]}")["live_data"]["details"]["timeseries"]
    return [[x["t"]/1000, round(x["v"], 2)] for x in j if x["t"]/1000 >= since]

def minutes():
    """Coinbase's past few hours: [end of the minute, price, BTC traded]. The last one is still going.
    It names the start and end because without them Coinbase hands out the same answer for 5 minutes, so the latest minutes are missing."""
    m = int(time.time()//60*60)
    return [[x[0]+60, float(x[4]), float(x[5])] for x in sorted(_get("https://api.exchange.coinbase.com/products/BTC-USD/candles", granularity=60, start=m-298*60, end=m+60))]

def trades(after=0):
    """Coinbase's latest trades, newer than trade number `after`: ([time, 1 if someone bought or -1 if someone sold, size], the newest number). Coinbase names the side that was waiting, so a "sell" is somebody buying."""
    x = _get("https://api.exchange.coinbase.com/products/BTC-USD/trades", limit=1000, **({"before": after} if after else {})); return [[iso(t["time"]), 1 if t["side"] == "sell" else -1, float(t["size"])] for t in reversed(x)], x[0]["trade_id"] if x else after

def usual_move(past=None):
    """Dollars BTC normally moves in one minute, from the past hour of Coinbase prices. The backtest measures it the same way."""
    c = [x[1] for x in (past or minutes())[-62:-1]]
    return statistics.stdev(math.log(b / a) for a, b in zip(c, c[1:])) * c[-1]

def open_market(series="KXBTC15M"):
    """The 15-minute market trading now (Bitcoin's, unless another is named), or None between markets."""
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    for m in _get(f"{KALSHI}/markets", series_ticker=series, status="open", limit=5)["markets"]:
        if m.get("floor_strike") and iso(m["open_time"]) <= now < iso(m["close_time"]):
            return dict(ticker=m["ticker"], target=float(m["floor_strike"]), close_ts=iso(m["close_time"]),
                        yes_bid=float(m["yes_bid_dollars"]), yes_ask=float(m["yes_ask_dollars"]))

def book(ticker):
    """Price and size someone could really buy at. Buying YES fills against NO bids, and the reverse."""
    b = _get(f"{KALSHI}/markets/{ticker}/orderbook", depth=20)["orderbook_fp"]
    asks = lambda bids: sorted((round(1 - float(p), 4), float(n)) for p, n in bids or [])
    return dict(up=asks(b.get("no_dollars")), down=asks(b.get("yes_dollars")))

POLY = "https://gateway.polymarket.us/v1"      # Polymarket's US app, open data without an account
def _poly(path, **p):
    r = _s.get(POLY+path, params=p, timeout=5); return r if r.status_code == 404 else (r.raise_for_status() or r)      # 404: it doesn't show this market's offers yet
def poly_slug(close): return time.strftime("cpc-btc-updown-15m-%Y-%m-%d-%H%Mz", time.gmtime(close-900))

def polymarket(close):
    """[time, what Up costs, what Down costs] on Polymarket's US app for the Bitcoin market that closes then, or None if it doesn't show it yet. A side nobody sells is None.
    Without an account it shows a new picture only every 30 seconds and repeats it in between, so this gives the time the picture was made, not the time it was asked for."""
    r = _poly(f"/markets/{poly_slug(close)}/bbo")
    if r.status_code == 404: return None
    d, h, p = r.json()["marketData"], r.headers, lambda k: float(d[k]["value"]) if d.get(k) else None; made = email.utils.parsedate_to_datetime(h["Last-Modified"]).timestamp() if h.get("Last-Modified") else time.time()-float(h.get("Age") or 0); bid = p("bestBid")
    return [made, p("bestAsk"), None if bid is None else round(1-bid, 4)]

def polymarket_history(close):
    """The same at the end of each finished minute of that market. Polymarket names a minute by its start, but the price is the one at its end."""
    r = _poly("/price-history", symbol=poly_slug(close), fixedInterval="INTERVAL_LIVE", fidelity=1)
    return [] if r.status_code == 404 else [[x["timestamp"]+60, x["longPrice"], x["shortPrice"]] for x in r.json().get("history") or [] if close-900 < x["timestamp"]+60 <= min(close, time.time())]

def poly_book(close):
    """(when these offers were true, when the picture was made, what Up and Down cost with how many are for sale) on Polymarket's US app, or None if it isn't trading. The picture is renewed every 30 seconds."""
    r = _poly(f"/markets/{poly_slug(close)}/book")
    if r.status_code == 404: return None
    d, h = r.json()["marketData"], r.headers; made = email.utils.parsedate_to_datetime(h["Last-Modified"]).timestamp() if h.get("Last-Modified") else time.time()-float(h.get("Age") or 0)
    if d.get("state") != "MARKET_STATE_OPEN" or not d.get("transactTime"): return None
    x = lambda k, f: sorted((round(f(float(q["px"]["value"])), 4), float(q["qty"])) for q in d.get(k) or []); return iso(d["transactTime"]), made, dict(up=x("offers", lambda p: p), down=x("bids", lambda p: 1-p))

def poly_result(close):
    """yes if Up won on Polymarket, no if Down did, None while it hasn't said."""
    r = _poly(f"/markets/{poly_slug(close)}/settlement"); v = None if r.status_code == 404 else r.json().get("settlement"); return {1.: "yes", 0.: "no"}.get(float(v)) if v is not None else None

def result(ticker):
    m = _get(f"{KALSHI}/markets/{ticker}")["market"]
    return (m.get("result") or None), m.get("expiration_value")

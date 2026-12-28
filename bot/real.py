"""Your own Kalshi trades, from the CSV the website exports. Adds what BTC was doing at each entry, and whether the bot's rules would have agreed.
Put the export in data/real/ and run: uv run python -m bot report"""
import csv, datetime as dt, json, math, statistics, time
from collections import Counter
from . import feeds
from .strategy import ROOT, fee, load_config, decide
DIR = ROOT/"data"/"real"; KNOWN = DIR/"markets.json"

def fills():
    """Every fill in the exports. If two exports overlap, shared lines count once. The account id column is ignored."""
    every = Counter()
    for f in sorted(DIR.glob("*.csv")): every |= Counter(tuple((c, v) for c, v in r.items() if c != "subtrader_id") for r in csv.DictReader(open(f)) if r.get("market_ticker", "").startswith("KXBTC15M"))
    when = lambda s: dt.datetime.fromisoformat(s).timestamp()
    out = [dict(ticker=r["market_ticker"], side="up" if r["side"] == "yes" else "down", n=float(r["quantity_fp"]), entry=float(r["entry_price_dollars"]), exit=float(r["exit_price_dollars"]), fees=float(r["open_fees_dollars"])+float(r["close_fees_dollars"]),
                pnl=float(r["realized_pnl_with_fees_dollars"]), opened=when(r["open_timestamp"]), closed=when(r["close_timestamp"])) for r in map(dict, every.elements())]
    return sorted(out, key=lambda r: r["opened"])

def candles(lo, hi):
    """Coinbase minute closes: {end of minute: price}."""
    out = {}
    while lo < hi:
        for c in feeds._get("https://api.exchange.coinbase.com/products/BTC-USD/candles", granularity=60, start=int(lo), end=int(min(hi, lo+290*60))): out[c[0]+60] = float(c[4])
        lo += 290*60; time.sleep(.2)
    return out

def enrich(L):
    """Adds the target, the result, BTC's gap at entry and minutes left."""
    px = candles(min(r["opened"] for r in L)-3900, max(r["opened"] for r in L)+60); cfg = load_config(); cfg["price"]["robinhood_offset"] = 0; seen = json.loads(KNOWN.read_text()) if KNOWN.exists() else {}
    for r in L:
        if r["ticker"] not in seen: m = feeds._get(f"{feeds.KALSHI}/markets/{r['ticker']}")["market"]; seen[r["ticker"]] = (float(m["floor_strike"]), feeds.iso(m["close_time"]), m.get("result")); time.sleep(.3)
        target, close, res = seen[r["ticker"]]; t = int(r["opened"]//60*60); c = [px[t-60*i] for i in range(60, -1, -1) if t-60*i in px]
        mv = statistics.stdev(math.log(b/a) for a, b in zip(c, c[1:]))*c[-1] if len(c) > 30 else None; left = (close-r["opened"])/60; gap = c[-1]-target if c else None; toward = gap*(1 if r["side"] == "up" else -1) if c else None
        won = (res == "yes") == (r["side"] == "up"); up = r["entry"] if r["side"] == "up" else 1-r["entry"]
        side, rule, _ = decide(cfg, c[-1], target, left, up, 1-up, mv) if c else (None, None, None)
        r.update(target=target, close=close, won=won, left=left, gap=gap, toward=toward, moves=toward/(mv*math.sqrt(max(left, .1))) if c and mv else None, early=r["closed"] < close-1, stake=r["n"]*r["entry"],
                 hold=r["n"]*(won-r["entry"]-fee(r["entry"])), bot=rule if side == r["side"] else None)
    KNOWN.write_text(json.dumps(seen)); return L

def orders(L):
    """Fills at the same second, market and side are one order."""
    out = {}
    for r in L:
        o = out.setdefault((r["ticker"], r["opened"], r["side"]), dict(ticker=r["ticker"], opened=r["opened"], side=r["side"], n=0, stake=0, pnl=0, fees=0, left=r["left"], gap=r["gap"], toward=r["toward"], moves=r["moves"], bot=r["bot"]))
        for k in ("n", "stake", "pnl", "fees"): o[k] += r[k]
    return list(out.values())

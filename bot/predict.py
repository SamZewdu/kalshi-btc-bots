"""The prediction bot: bets on the chances the research loop came up with. Pretend money; places no orders.

Once a minute it starts from Kalshi's own price and corrects it a little for three things: how far BTC is from the target after allowing for how far Kalshi's price has been running from Coinbase's, how big that difference is, and how far Coinbase is from Bitstamp.
It buys either side when its chance beats the cost and the fee by 2 cents. The rule and its weights are locked, exactly as tested in research/judge.py. It never learns more, so every bet tests the same thing."""
import csv, datetime as dt, json, math, statistics, threading, time
from . import feeds, ledger, real_money
from .chance import blocked, score
from .strategy import ROOT, fee, load_config
MODEL, CSV, LOOKS, WAITING, PAGE = ROOT/"bot"/"predict_model.json", ROOT/"data"/"predict_trades.csv", ROOT/"data"/"predict_looks.csv", ROOT/"data"/"predict_waiting.json", ROOT/"vault"/"Prediction bot.md"
COLS = ["ticker", "entered", "side", "btc", "target", "gap", "minutes_left", "chance", "cost", "edge", "contracts", "fee", "result", "settled_at", "pnl", "eager", "need"]
LOOK = ["ticker", "at", "minutes_left", "gap", "basis", "split", "move", "kalshi", "chance", "up_cost", "down_cost", "result"]
DEFAULTS = dict(enabled=False, dollars_per_trade=10, max_loss_per_day=None, max_drop_from_peak=150)
EDGE, SPREAD, MAX_AGE, MARKETS = .02, .03, 5, 8
CHOICES = [dict(name="Normal", does="Its settings are locked, so every bet tests the same rule.", past="On past markets it hadn't learned from: 2 or 3 bets a day, made about 3¢ a contract after fees. Luck could still explain it.")]
WEIGHTS = json.loads(MODEL.read_text())["weights"]
_extras = {}      # the slow-moving part of the latest look, which the page uses too

def settings(cfg): return {**DEFAULTS, **(cfg.get("predict_bot") or {})}
def clip(x, a): return max(-a, min(a, x))

def chance(gap, left, mid, e):
    """The chance of Up. gap is Coinbase's price minus the target; left is whole minutes; mid is Kalshi's price for Up; e comes from extras()."""
    p = max(.004, min(.996, mid)); q = math.log(p/(1-p)); t = left/10; x = [1, t]
    for v in (q, q*abs(q)/3, clip((gap+e["basis"])/(e["move"]*math.sqrt(max(left-1+1/3, .1))), 6), clip(e["basis"]/e["move"], 3), e["split"]): x += [v, v*t]
    return 1/(1+math.exp(-(q+sum(a*b for a, b in zip(x, WEIGHTS)))))

def extras(coinbase, bitstamp, targets, at):
    """What changes slowly, from prices at the end of each minute up to `at`. None if too much is missing.
    coinbase and bitstamp are {end of the minute: price}. targets is [(when the market opened, its target)], oldest first: Kalshi's own average price at that moment."""
    def price(x, t): return next((x[t-60*n] for n in range(3) if t-60*n in x), None)      # a minute nobody traded keeps the price before it
    c = [price(coinbase, at-60*n) for n in range(60, -1, -1)]; b = [price(bitstamp, at-60*n) for n in range(59, -1, -1)]
    if None in c or sum(v is not None for v in b) < 30 or b[-1] is None: return None
    move = statistics.stdev(math.log(y/x) for x, y in zip(c, c[1:]))*c[-1]; apart = [x-y for x, y in zip(c[1:], b) if y is not None]
    off = [k-(u+v)/2 for t, k in targets[-MARKETS:] if (u := price(coinbase, t)) and (v := price(coinbase, t-60))]
    return dict(move=move, basis=statistics.median(off) if len(off) >= 3 else 0., split=clip((apart[-1]-statistics.median(apart))/move, 3)) if move else None

def choose(p, up, down):
    """-> (side, contracts, cost, chance, edge) of the better side, whether or not it's good enough. up and down are (contracts, average cost)."""
    x = [(s, n, c, q, q-c-fee(c)) for s, (n, c), q in (("up", up, p), ("down", down, 1-p)) if c and 0 < c < 1]; return max(x, key=lambda r: r[4]) if x else None

def problem(b): return "Nobody is selling on one side" if not b["up"] or not b["down"] else "Kalshi's buy and sell prices are too far apart" if b["up"][0][0]+b["down"][0][0]-1 > SPREAD+1e-9 else ""
def middle(b): return (b["up"][0][0]+1-b["down"][0][0])/2

def gather(mk):
    """Asks Coinbase, Bitstamp and Kalshi for what extras() needs."""
    at = int(time.time()//60*60); opened = round(mk["close_ts"]-900)
    old = feeds._get(f"{feeds.KALSHI}/markets", series_ticker="KXBTC15M", limit=20, min_close_ts=opened-900*MARKETS, max_close_ts=opened+1)["markets"]
    targets = sorted({round(feeds.iso(m["close_time"])-900): float(m["floor_strike"]) for m in old if m.get("floor_strike")}.items() | {(opened, mk["target"])})
    bs = {int(r["timestamp"])+60: float(r["close"]) for r in feeds._get("https://www.bitstamp.net/api/v2/ohlc/btcusd/", step=60, limit=70)["data"]["ohlc"]}
    return extras({r[0]: r[1] for r in feeds.minutes()}, bs, targets, at)

def known(ticker): return _extras.get("e") if _extras.get("ticker") == ticker and time.time()-_extras.get("at", 0) < 150 else None

def look(mk, k, o):
    """One look at the live market with k whole minutes left. -> (what it saw, the bet or None)"""
    from .paper import fill
    e = gather(mk)
    if not e: return None, None
    _extras.update(ticker=mk["ticker"], at=time.time(), e=e); btc, at = feeds.coinbase(); b = feeds.book(mk["ticker"]); now = time.time()
    if now-at > MAX_AGE or problem(b): return None, None
    gap = btc-mk["target"]; mid = middle(b); p = chance(gap, k, mid, e); left = (mk["close_ts"]-now)/60; stamp = dt.datetime.now().astimezone().isoformat(timespec="seconds"); up, down = (fill(b[s], o["dollars_per_trade"]) for s in ("up", "down")); best = choose(p, up, down)
    seen = dict(ticker=mk["ticker"], at=stamp, minutes_left=round(left, 2), gap=round(gap, 2), basis=round(e["basis"], 2), split=round(e["split"], 3), move=round(e["move"], 2), kalshi=round(mid, 4), chance=round(p, 4), up_cost=up[1] or "", down_cost=down[1] or "", result="")
    if not best or best[4] < EDGE: return seen, None
    side, n, c, q, edge = best
    return seen, dict(ticker=mk["ticker"], entered=stamp, side=side, btc=round(btc, 2), target=mk["target"], gap=round(gap, 2), minutes_left=round(left, 2), chance=round(q, 4), cost=round(c, 4), edge=round(edge, 4), contracts=n, fee=round(n*fee(c), 4), result="", settled_at="", pnl="", eager="Normal", need=100*EDGE)

def save(rows):
    tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV); page(rows)

def waiting():
    try: return list(json.loads(WAITING.read_text()))
    except (OSError, ValueError): return []

def wait_for(looks): tmp = WAITING.with_suffix(".tmp"); tmp.write_text(json.dumps(looks)); tmp.replace(WAITING)

def settle(rows, looks):
    """Asks Kalshi how finished markets ended. Returns the looks still waiting."""
    ended = {}
    for t in {r["ticker"] for r in rows if not r["result"]} | {r["ticker"] for r in looks}:
        res, val = feeds.result(t)
        if res in ("yes", "no"): ended[t] = (res, val)
    if not ended: return looks
    for r in rows:
        if not r["result"] and r["ticker"] in ended: ledger.settle(r, ended[r["ticker"]][0]); r["settled_at"] = ended[r["ticker"]][1]; print(f"  PREDICTION BOT {r['ticker']} {r['result']} ${r['pnl']:+.2f}", flush=True)
    over = [{**r, "result": ended[r["ticker"]][0]} for r in looks if r["ticker"] in ended]; still = [r for r in looks if r["ticker"] not in ended]
    if over:
        new = not LOOKS.exists()
        with open(LOOKS, "a", newline="") as f:
            w = csv.DictWriter(f, LOOK)
            if new: w.writeheader()
            w.writerows(over)
        wait_for(still)
    save(rows); return still

def page(rows):
    from .solo import marks
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; done = [r for r in rows if r["result"]]; n = len(done); looks = ledger.read(LOOKS); s = score(looks); m = marks(rows, settings(load_config()))
    out = ["# Prediction bot", "", f"No real money. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", "It tests the predictions from the [[Research loop]] on new markets. On past markets they were slightly closer than Kalshi's own price, but betting on them wasn't proven to make money.", "",
           "## Its rule, locked", "", "- **When:** once a minute, with 14 to 1 minutes left. One bet per market.", "- **Chance:** starts from Kalshi's price, then corrects it a little for how far Kalshi's price runs from Coinbase's, and Coinbase's from Bitstamp's.",
           f"- **Buys:** either side, when its chance beats the cost and the fee by {100*EDGE:g}¢ or more. That can be the side BTC is not on.", "- It has no slider and doesn't learn any more.", "",
           "## Results", "", "| Finished bets | Won | It expected | Needed to break even | Profit |", "|---|---|---|---|---|",
           f"| {n} | " + (f"{sum(r['result'] == 'won' for r in done)/n:.1%} | {sum(float(r['chance']) for r in done)/n:.1%} | {sum(float(r['cost'])+fee(float(r['cost'])) for r in done)/n:.1%} | {cash(sum(float(r['pnl']) for r in done))} |" if n else "| | | |"), "",
           "## Are its predictions closer than Kalshi's price?", "", f"{len(looks):,} looks at {len({r['ticker'] for r in looks}):,} markets. Average miss, where lower is better: **{s[0]:.5f}** for the bot, **{s[1]:.5f}** for Kalshi's price. The difference is tiny, so it takes thousands of markets to mean anything." if s else "Nothing finished yet.", "",
           "## Pass marks before real money", "", *[f"- [{'x' if ok else ' '}] {what} ({how})" for ok, what, how in m], "", "The same marks as the [[Solo bot]]. Even with all four ticked, real money is the owner's decision.", "", "## Latest bets", "", "| Time | Side | Minutes left | BTC from target | Price | Its chance | Result | Profit |", "|---|---|---|---|---|---|---|---|"]
    for r in rows[::-1][:40]: g = float(r["gap"]); out.append(f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {float(r['minutes_left']):.0f} | {'-' if g < 0 else '+'}${abs(g):.0f} | {100*float(r['cost']):.1f}¢ | {float(r['chance']):.0%} | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} |")
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def run(stop=None):
    rows, looks, mk, last, seen = ledger.read(CSV), waiting(), None, 0, set(); page(rows)
    while not (stop and stop.is_set()):
        try:
            if time.time()-last > 30: last = time.time(); looks = settle(rows, looks)
            if mk is None or time.time() >= mk["close_ts"]: mk = None; mk = feeds.open_market(); seen = {math.ceil(float(r["minutes_left"])) for r in looks if mk and r["ticker"] == mk["ticker"]}
            left = (mk["close_ts"]-time.time())/60 if mk else 0; k = math.ceil(left); o = settings(load_config())
            if o["enabled"] and 1 <= k <= 14 and k-left < .25 and k not in seen:      # just after each full minute, like the past prices it learned from
                s, t = look(mk, k, o); seen.add(k)
                if s: looks.append(s); wait_for(looks)
                if t and not any(r["ticker"] == mk["ticker"] for r in rows):
                    why = blocked(o, rows, dt.date.today(), "predict")
                    if why: print(f"  PREDICTION BOT would buy {t['side']}, but: {why}", flush=True)
                    else: rows.append(t); save(rows); real_money.follow("predict", t); print(f"  PREDICTION BOT buys {t['side']} x{t['contracts']} at {t['cost']}: chance {t['chance']:.1%}, edge {100*t['edge']:.1f} cents", flush=True)
        except Exception as e: print(f"  prediction bot: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(2)

def start(): threading.Thread(target=run, daemon=True).start()

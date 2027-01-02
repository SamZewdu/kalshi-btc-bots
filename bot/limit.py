"""A separate paper test: name a price and wait, instead of buying at once. Places no orders and shares nothing with the main bot's results.

At each signal it notes two pretend trades: buying now (with Kalshi's fee), and a limit order at the best price on our side (no fee).
The limit order counts as filled only after everyone already waiting at that price has been filled, judged from Kalshi's real trades."""
import copy, csv, datetime as dt, threading, time
from . import eager, feeds, ledger
from .strategy import ROOT, load_config, decide, fee, needed, stopped
CSV, PAGE = ROOT/"data"/"limit_test.csv", ROOT/"vault"/"Limit order test.md"
COLS = ["ticker","signal_at","rule","side","gap","minutes_left","now_contracts","now_cost","limit_price","limit_contracts","queue_ahead","filled","seconds_to_fill","result","now_pnl","limit_pnl","eager","need"]
# Fixed on purpose, so changing your own rules doesn't mix two different tests together.
RULES = dict(main_rule=dict(enabled=True, min_minutes_left=8, max_minutes_left=11, min_multiplier=1.2, min_gap_dollars=0, min_gap_moves=1),
             late_rule=dict(enabled=False, min_minutes_left=2, max_minutes_left=5, max_multiplier=1.2, min_gap_dollars=300, min_gap_moves=0))      # late rule off since 1 Jan 2027: it bet under 1.2x

def filled(trades, side, price, queue, want):
    """How many of our contracts these trades would have filled. A trade past our price fills us fully; at our price, the queue goes first."""
    vol = 0.0
    for t in trades:
        if t["taker_side"] != ("no" if side == "up" else "yes"): continue        # only sellers hitting our side of the book
        p = float(t["yes_price_dollars" if side == "up" else "no_price_dollars"])
        if p < price - 1e-9: return want
        if p < price + 1e-9: vol += float(t["count_fp"])
    return round(min(want, max(0.0, vol - queue)), 2)

def rest(ticker, side, price, queue, want, seconds, close_ts):
    """Leave the pretend order up for this long. Returns (contracts filled, seconds taken)."""
    t0 = since = time.time(); seen, missed = {}, 0
    while True:
        time.sleep(5); over = time.time() - t0 >= seconds or time.time() >= close_ts - 5; cur = None
        try:
            while True:
                j = feeds._get(feeds.KALSHI + "/markets/trades", ticker=ticker, min_ts=int(max(t0, since - 5)), limit=1000, **({"cursor": cur} if cur else {}))
                for t in j["trades"]:
                    if t0 < feeds.iso(t["created_time"]) <= t0 + seconds: seen[t["trade_id"]] = t
                cur = j.get("cursor")
                if not cur or not j["trades"]: break
            since, missed = time.time(), 0
        except Exception:
            missed += 1                       # the next look reaches back to the last good one, so nothing is lost
            if missed > 5: raise
            over = False
        n = filled(seen.values(), side, price, queue, want)
        if n >= want or over: return n, round(time.time() - t0, 1)

def settle(rows):
    changed = False
    for r in rows:
        if r["result"]: continue
        res, _ = feeds.result(r["ticker"])
        if res in ("yes", "no"):
            won = (res == "yes") == (r["side"] == "up"); n, c, k, p = (float(r[x]) for x in ("now_contracts","now_cost","filled","limit_price"))
            r.update(result="won" if won else "lost", now_pnl=round(n * (won - c - fee(c)), 2), limit_pnl=round(k * (won - p), 2)); changed = True
    if changed: save(rows)

def save(rows):
    tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV); page(rows)

def page(rows):
    done = [r for r in rows if r["result"]]; got = [r for r in done if float(r["filled"]) > 0]
    f = lambda x, k: sum(float(r[k]) for r in x); per = lambda x, k, n: f"{100 * f(x, k) / f(x, n):+.1f} cents" if x and f(x, n) else ""
    won = lambda x: f"{sum(r['result'] == 'won' for r in x) / len(x):.0%}" if x else ""
    out = ["# Limit order test", "", f"Pretend money, separate from the [[Scoreboard]]. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "",
           "Each signal is tried two ways at the same moment. **Buy now** pays the price on offer plus Kalshi's fee. **Limit order** names the best price on our side, waits, and pays no fee, but it may not fill. "
           "It counts as filled only after everyone already waiting at that price.", "",
           "The rules are fixed for this test and don't follow config.yaml: main at 1 normal move, late at $300. Only the eagerness slider on the live page changes them.", "",
           "| | Finished signals | Entered | Won | Per contract | Profit |", "|---|---|---|---|---|---|",
           f"| Buy now | {len(done)} | {len(done)} | {won(done)} | {per(done, 'now_pnl', 'now_contracts')} | ${f(done, 'now_pnl'):+.2f} |",
           f"| Limit order | {len(done)} | {len(got)} | {won(got)} | {per(got, 'limit_pnl', 'filled')} | ${f(got, 'limit_pnl'):+.2f} |", "",
           "Don't read much into this before a few hundred signals. Expect roughly 10 to 15 a day.", "", "## Latest signals", "",
           "| Time | Rule | Side | Buy now at | Limit at | Filled | Result |", "|---|---|---|---|---|---|---|"]
    for r in rows[::-1][:30]:
        share = float(r["filled"]) / float(r["limit_contracts"]); how = "no" if share == 0 else ("yes" if share >= .999 else f"{share:.0%}") + f", {float(r['seconds_to_fill']):.0f}s"
        out.append(f"| {r['signal_at'][5:16].replace('T', ' ')} | {r['rule']} | {r['side']} | {float(r['now_cost']):.3f} | {float(r['limit_price']):.3f} | {how} | {r['result'] or 'open'} |")
    out += eager.table(rows, "limit_pnl"); PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out) + "\n")

def test_config(cfg): c = copy.deepcopy(cfg); c.update(copy.deepcopy(RULES)); return c

def signal(cfg, mk):
    """The same look at the market as the main bot, with this test's fixed rules. Returns a row and the order to rest, or None."""
    from .paper import fill
    left = (mk["close_ts"] - time.time()) / 60; price, at = feeds.robinhood()
    if time.time() - at > cfg["safety"]["max_quote_age_seconds"]: return None
    b = feeds.book(mk["ticker"])
    if not b["up"] or not b["down"] or b["up"][0][0] + b["down"][0][0] - 1 > cfg["safety"]["max_spread"]: return None
    usd = cfg["money"]["dollars_per_trade"]; (nu, cu), (nd, cd) = (fill(b[s], usd) for s in ("up", "down"))
    side, rule, why = decide(cfg, price, mk["target"], left, cu, cd, mk.get("move"))
    if not side: return None
    n, c = (nu, cu) if side == "up" else (nd, cd); other, queue = b["down" if side == "up" else "up"][0]; p = round(1 - other, 4)      # best bid on our side
    if p <= 0: return None
    return dict(ticker=mk["ticker"], signal_at=dt.datetime.now().astimezone().isoformat(timespec="seconds"), rule=rule, side=side, gap=round(price - mk["target"], 2), minutes_left=round(left, 2),
                now_contracts=n, now_cost=round(c, 4), limit_price=p, limit_contracts=round(usd / p, 2), queue_ahead=round(queue, 2), filled=0, seconds_to_fill="", result="", now_pnl="", limit_pnl="", eager=eager.name("limit"), need=round(needed(cfg[rule+"_rule"], mk.get("move"), left), 2))

def run(stop=None):
    rows, mk, last = ledger.read(CSV), None, 0; page(rows)
    while not (stop and stop.is_set()):
        try:
            if time.time() - last > 30: settle(rows); last = time.time()
            if mk is None or time.time() >= mk["close_ts"]: mk = feeds.open_market()
            cfg = load_config(); opt = cfg.get("limit_test") or {}
            left = (mk["close_ts"] - time.time()) / 60 if mk else 0
            if opt.get("enabled") and mk and not stopped() and (2 <= left <= 5 or 8 <= left <= 11) and not any(r["ticker"] == mk["ticker"] for r in rows):
                if time.time() - mk.get("move_at", 0) > 60: mk["move"] = feeds.usual_move(); mk["move_at"] = time.time()
                r = signal(eager.rules(test_config(cfg), "limit"), mk)
                if r:
                    rows.append(r); save(rows)
                    try: r["filled"], r["seconds_to_fill"] = rest(r["ticker"], r["side"], r["limit_price"], r["queue_ahead"], r["limit_contracts"], opt.get("wait_seconds", 60), mk["close_ts"])
                    except Exception: rows.remove(r); save(rows); raise        # can't tell whether it filled, so don't count it
                    save(rows); print(f"  LIMIT TEST {r['side']} at {r['limit_price']} ({r['rule']}): filled {r['filled']} of {r['limit_contracts']}, buying now was {r['now_cost']}", flush=True)
        except Exception as e: print(f"  limit test: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(2)

def start(): threading.Thread(target=run, daemon=True).start()

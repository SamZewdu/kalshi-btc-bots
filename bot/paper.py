"""Watch the live market and record pretend trades at prices that were really on offer. Places no orders itself. If the owner switched real bets on, bot/real_money.py copies the bets of the bot the owner chose."""
import datetime as dt, fcntl, time
from . import eager, feeds, ledger, real_money, selling, stops
from .strategy import ROOT, load_config, decide, fee, moves, needed, stopped

def only_one(path=ROOT/"data"/"running.lock"):
    """Two copies would bet twice in the same files, so a second one refuses to start. Keep what this returns: the lock lasts as long as it does."""
    f = open(path, "a")
    try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError: raise SystemExit("The bots are already running, so this copy didn't start.")
    _held.append(f); return f
_held = []

def fill(asks, dollars):
    """Walk the real order book and return (contracts, average cost) for this many dollars."""
    left, n, spent = dollars, 0.0, 0.0
    for p, size in asks:
        if p <= 0: continue
        k = min(size, left / p); n += k; spent += k * p; left -= k * p
        if left < 0.005: return round(n, 2), spent / n
    return 0, None      # not enough on offer

def blocked(cfg, rows, today):
    x = [t for t in rows if ledger.day(t) == today]; m = cfg["money"]
    lost = -sum(float(t["pnl"]) for t in x if t["result"])
    at_risk = sum(float(t["contracts"]) * float(t["cost"]) + float(t["fee"]) for t in x if not t["result"])
    if m.get("max_loss_per_day") and lost + at_risk + m["dollars_per_trade"] > m["max_loss_per_day"]: return "daily loss limit"
    if m.get("max_trades_per_day") and len(x) >= m["max_trades_per_day"]: return "daily trade limit"

def settle_open(rows):
    changed = False
    for t in rows:
        if not ledger.waiting(t): continue
        res, val = feeds.result(t["ticker"])
        if res in ("yes", "no"):
            ledger.finish(t, res); t["settled_at"] = val; ledger.note(t); changed = True
            print(f"  {t['ticker']} {t['result']} ${t['pnl']:+.2f}", flush=True)
    if changed: ledger.write(rows); ledger.scoreboard(rows)

def watch(seen, cfg, price, target, left, cu, cd, move=None):
    """Remember how close this market came to each rule, so a skipped market can be explained."""
    gap = price - cfg["price"]["robinhood_offset"] - target; cost, g = (cu if gap > 0 else cd), abs(gap)
    for name, r in (("main", cfg["main_rule"]), ("late", cfg["late_rule"])):
        if not r["min_minutes_left"] <= left <= r["max_minutes_left"]: continue
        seen[name] = max(seen.get(name, 0), g)
        if cost and 0 < cost < 1 and (1/cost > r["min_multiplier"] if name == "main" else 1/cost <= r["max_multiplier"]):
            seen[name+"_ok"] = max(seen.get(name+"_ok", 0), g)
            if g >= r["min_gap_dollars"]: seen[name+"_moves"] = max(seen.get(name+"_moves", 0), moves(g, move, left))

def explain(seen, cfg, name):
    """Why one rule didn't enter this market, in plain words."""
    r = cfg[name + "_rule"]; need = r["min_gap_dollars"]
    if not r["enabled"]: return "off"
    if name not in seen: return "not watched"
    if seen[name] < need: return f"biggest gap ${seen[name]:.0f}, needs ${need:g}"
    if seen.get(name+"_ok", 0) < need: return f"gap reached ${seen[name]:.0f}, but the multiplier was " + (f"{r['min_multiplier']:g}x or less" if name == "main" else f"above {r['max_multiplier']:g}x")
    if r.get("min_gap_moves", 0) and seen.get(name+"_moves", 0) < r["min_gap_moves"]: return f"gap was {seen.get(name+'_moves', 0):.1f} normal moves, needs {r['min_gap_moves']:g}"
    return seen.get("stop") or "stopped by a safety check"

def step(cfg, rows, mk, seen):
    """One look at the market. Returns a new trade or None, plus the reason."""
    left = (mk["close_ts"] - time.time()) / 60
    price, at = feeds.robinhood(); age = time.time() - at
    if age > cfg["safety"]["max_quote_age_seconds"]: return None, f"Robinhood price is {age:.0f}s old"
    b = feeds.book(mk["ticker"])
    if not b["up"] or not b["down"]: return None, "empty order book"
    if b["up"][0][0] + b["down"][0][0] - 1 > cfg["safety"]["max_spread"]: return None, "spread too wide"
    (nu, cu), (nd, cd) = (fill(b[s], cfg["money"]["dollars_per_trade"]) for s in ("up", "down"))
    watch(seen, cfg, price, mk["target"], left, cu, cd, mk.get("move"))
    side, rule, why = decide(cfg, price, mk["target"], left, cu, cd, mk.get("move"))
    if not side: return None, why
    now = dt.datetime.now().astimezone(); stop = "stopped by the STOP file" if stopped() else blocked(cfg, rows, now.date())
    if stop: seen["stop"] = stop; return None, stop
    n, c = (nu, cu) if side == "up" else (nd, cd)
    return dict(ticker=mk["ticker"], entered=now.isoformat(timespec="seconds"), rule=rule, side=side, robinhood=round(price, 2), target=mk["target"],
                gap=round(price - cfg["price"]["robinhood_offset"] - mk["target"], 2), minutes_left=round(left, 2), contracts=n, cost=round(c, 4),
                multiplier=round(1 / c, 3), fee=round(n * fee(c), 4), result="", settled_at="", pnl="", eager=eager.name("main"), need=round(needed(cfg[rule+"_rule"], mk.get("move"), left), 2)), why

def run(minutes=None):
    end = time.time() + minutes * 60 if minutes else float("inf")
    cfg, rows, mk, last, shown, seen, bad = load_config(), ledger.read(), None, 0, "", {}, ""
    ledger.scoreboard(rows); print("Paper mode: pretend money, no orders are placed. Stop with Ctrl+C.", flush=True)
    from . import limit; limit.start()      # the separate limit-order test, off unless limit_test is enabled in config.yaml
    from . import side; side.start()        # new rules tried next to yours, off unless rule_tests is enabled in config.yaml
    from . import chance; chance.start()    # the second pretend bot, off unless chance_bot is enabled in config.yaml
    from . import dip; dip.start()          # the main bot's pick, bought only after a dip, off unless dip_bot is enabled in config.yaml
    from . import every; every.start()    # bets in every single market, off unless every_bot is enabled in config.yaml
    from . import gold; gold.start()      # the main rule on Kalshi's gold markets, off unless gold_bot is enabled in config.yaml
    from . import solo; solo.start()      # the candidate to run on its own, off unless solo_bot is enabled in config.yaml
    from . import predict; predict.start()      # bets on the research loop's predictions, off unless predict_bot is enabled in config.yaml
    from . import solofilter; solofilter.start()      # the solo rule, when a model agrees with the price, off unless filter_bot is enabled in config.yaml
    stops.start()                           # looks once a minute at whether the Main bot should sell early, and compares ways to do it. Off when stop_test and sell_early are both off in config.yaml
    from . import ev, ev_wide, favorite; ev.start()  # favorite waits at the best price on a 70 to 90¢ side, off unless favorite_bot is enabled. ev_wide is the same with offers further under, off unless ev_wide_bot is enabled
               # offers a little under the fair price and waits, off unless ev_bot is enabled in config.yaml
    from . import winners; winners.start()  # buys what Polymarket's steadiest winners hold, off unless winners_bot is enabled in config.yaml
    from . import polymain; polymain.start()  # makes the Main bot's bets on Polymarket, off unless polymarket_bot is enabled in config.yaml
    selling.start()                         # the cash out and sell early switches, for the bots that don't sell in their own loop
    from . import coach; coach.start()    # once a day it compares the bots' settings on new markets, off unless evidence_check is enabled in config.yaml
    real_money.start()                      # checks on real bets, if the owner connected a Kalshi account
    from . import view; view.start()        # the live page at http://localhost:8777
    while time.time() < end:
        try:
            view.beat()
            try: cfg = load_config(); bad = ""      # a change to config.yaml counts within seconds
            except Exception as e:
                if str(e) != bad: bad = str(e); print(f"config.yaml has a problem, keeping the old settings: {e}", flush=True)
            use = eager.rules(cfg, "main")
            if time.time() - last > 20: settle_open(rows); last = time.time()
            sale = (stops.sale(cfg, rows[-1]) or selling.main_sale(rows[-1])) if rows else None
            if sale: ledger.sell(rows[-1], sale); ledger.write(rows); real_money.sell("main", rows[-1], sale["price"]); ledger.note(rows[-1]); ledger.scoreboard(rows); print(f"  PRETEND SALE {rows[-1]['ticker']} at {sale['price']} with {sale['left']:.1f} minutes left ${sale['pnl']:+.2f}", flush=True)      # a real copy of this bet is sold too
            if mk is None or time.time() >= mk["close_ts"]:
                if mk and not any(t["ticker"] == mk["ticker"] for t in rows):
                    ledger.skip(dict(closed=f"{dt.datetime.fromtimestamp(mk['close_ts']):%Y-%m-%d %H:%M}", ticker=mk["ticker"], main=explain(seen, use, "main"), late=explain(seen, use, "late"),
                                     failed_checks=seen.get("failed", 0))); ledger.scoreboard(rows)
                seen = {}; mk = None; mk = feeds.open_market()
                view.keep_accounts()
                if mk: print(f"{dt.datetime.now():%H:%M} {mk['ticker']} target ${mk['target']:,.2f}", flush=True)
            if mk and time.time() - mk.get("move_at", 0) > 60: mk["move_at"] = time.time(); mk["move"] = feeds.usual_move()
            if mk and not any(t["ticker"] == mk["ticker"] for t in rows):
                t, why = step(use, rows, mk, seen)
                if t:
                    rows.append(t); ledger.write(rows); real_money.follow("main", t); ledger.note(t); ledger.scoreboard(rows)
                    print(f"  PRETEND BUY {t['side']} x{t['contracts']} at {t['cost']} ({t['rule']}: {why})", flush=True)
                elif why.split(":")[0] != shown: shown = why.split(":")[0]; print(f"  waiting: {why}", flush=True)
        except Exception as e: seen["failed"] = seen.get("failed", 0) + 1; print(f"  {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(2)

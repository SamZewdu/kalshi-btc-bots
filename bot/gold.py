"""The gold bot: the Main bot's early rule on Kalshi's 15-minute gold markets. No real money; places no orders, and real bets can't follow it.

It goes by Kalshi's own live gold line, which comes from Pyth. The last price on it before the close is the one Kalshi settles on, so a jump in the last second counts in full.
Like the Solo bot it looks once a minute, because that is how the rule was tested on past gold markets (study/gold.py). The rule is locked, so every bet tests the same thing.
Gold pauses at weekends and for a while each day. Then there is no market and the bot waits."""
import csv, datetime as dt, math, statistics, threading, time
from . import feeds, ledger
from .chance import blocked
from .strategy import ROOT, fee, load_config
SERIES, CSV, PAGE = "KXGOLD15M", ROOT/"data"/"gold_trades.csv", ROOT/"vault"/"Gold bot.md"
COLS = ["ticker", "entered", "side", "gold", "target", "gap", "minutes_left", "ahead", "contracts", "cost", "multiplier", "fee", "result", "settled_at", "pnl", "eager", "need"]
RULE = dict(first=11, last=8, ahead=1, most=1/1.2)      # minutes left, normal moves, price per contract (a multiplier above 1.2x)
DEFAULTS = dict(enabled=False, dollars_per_trade=10, max_loss_per_day=None, max_drop_from_peak=150)
SPREAD, MAX_AGE, JUDGE = .03, 10, 300
CHOICES = [dict(name="Normal", does="Its settings are locked, so every bet tests the same rule.", past="On past gold markets: 3 or 4 bets a day, lost 0.9¢ a contract after fees over 133 bets. Too few to say either way.")]
_now, _asked = {}, [0]      # the gold market this second, for the page; and when the page last asked

def settings(cfg): return {**DEFAULTS, **(cfg.get("gold_bot") or {})}

def usual_move(line, now):
    """Dollars gold normally moves in one minute, from the past hour of Kalshi's line. None if too much is missing or it stood still."""
    at = {int(t): p for t, p in line}; end = int(now//60*60); c = [at.get(end-60*n-1) for n in range(60, -1, -1)]      # the price at the end of each full minute
    r = [math.log(b/a) for a, b in zip(c, c[1:]) if a and b]
    return (statistics.stdev(r)*line[-1][1] or None) if len(r) >= 30 else None

def checks(gap, left, move, cost):
    """What it needs before it buys the side gold is on. All of them must be true."""
    far = abs(gap)/(move*math.sqrt(left)) if move and left > 0 else 0
    return dict(far=far, time_ok=RULE["last"]-1 < left <= RULE["first"], gap_ok=far >= RULE["ahead"], price_ok=bool(cost) and 0 < cost < RULE["most"])

def view(mk, line, b, now, o):
    """Everything it sees right now. The bot decides with this, and the page shows the same thing."""
    from .paper import fill
    left = (mk["close_ts"]-now)/60; at, gold = line[-1] if line else (0, None); move = usual_move(line, now) if line else None; gap = gold-mk["target"] if gold else 0; side = "up" if gap >= 0 else "down"; n, cost = fill(b[side], o["dollars_per_trade"])
    problem = f"Kalshi's gold price is {now-at:.0f} seconds old" if gold and now-at > MAX_AGE else "No gold price yet" if not gold else "Nobody is selling on one side" if not b["up"] or not b["down"] else "Kalshi's buy and sell prices are too far apart" if b["up"][0][0]+b["down"][0][0]-1 > SPREAD+1e-9 else "Gold's past hour isn't known yet" if not move else ""
    return dict(left=left, gold=gold, move=move, gap=gap, side=side, contracts=n, cost=cost, problem=problem, **checks(gap, left, move, cost))

def decide(v): return not v["problem"] and v["time_ok"] and v["gap_ok"] and v["price_ok"]

def bet(mk, v): return dict(ticker=mk["ticker"], entered=dt.datetime.now().astimezone().isoformat(timespec="seconds"), side=v["side"], gold=round(v["gold"], 2), target=mk["target"], gap=round(v["gap"], 2), minutes_left=round(v["left"], 2), ahead=round(v["far"], 2), contracts=v["contracts"], cost=round(v["cost"], 4),
                             multiplier=round(1/v["cost"], 3), fee=round(v["contracts"]*fee(v["cost"]), 4), result="", settled_at="", pnl="", eager="Normal", need=round(RULE["ahead"]*v["move"]*math.sqrt(v["left"]), 2))

def look(mk, o):
    """Asks Kalshi for the gold line and the order book, and keeps what it saw for the page."""
    line = feeds.kalshi_line(mk["ticker"], 0); b = feeds.book(mk["ticker"]); now = time.time(); v = view(mk, line, b, now, o); path = [p for p in line if p[0] >= mk["close_ts"]-900]
    _now.update(ticker=mk["ticker"], target=mk["target"], close=mk["close_ts"], at=now, line=path[:-1][::5]+path[-1:], seen=v); return v

def known(stop=None):
    """For the page: (the gold market, what the bot needs). (None, None) while gold is paused."""
    _asked[0] = time.time(); x = dict(_now)
    if not x.get("ticker") or time.time() >= x["close"]: return None, None
    v, now, c = x.pop("seen"), time.time(), x["close"]; left = (c-now)/60; opens, closes = c-60*RULE["first"], c-60*RULE["last"]+15; state = "soon" if now < opens else "over" if now > closes else "wait"; problem = stop or v["problem"] or (f"It last looked {now-x['at']:.0f} seconds ago" if now-x["at"] > 90 else "")
    return x, dict(at=now, kind="solo", state="buy" if state == "wait" and not problem and v["gap_ok"] and v["price_ok"] else state, side=v["side"], gap=round(v["gap"], 2), cost=v["cost"], problem=problem, opens=opens, closes=closes, most=RULE["most"], need=round(RULE["ahead"]*v["move"]*math.sqrt(max(left, 0)), 2) if v["move"] else None, gap_ok=v["gap_ok"], price_ok=v["price_ok"])

def save(rows):
    CSV.parent.mkdir(exist_ok=True); tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV); page(rows)

def settle(rows):
    changed = False
    for r in rows:
        if r["result"]: continue
        res, val = feeds.result(r["ticker"])
        if res in ("yes", "no"): ledger.settle(r, res); r["settled_at"] = val; changed = True; print(f"  GOLD BOT {r['ticker']} {r['result']} ${r['pnl']:+.2f}", flush=True)
    if changed: save(rows)

def page(rows):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; done = [r for r in rows if r["result"]]; n = len(done); total = sum(float(r["pnl"]) for r in done)
    out = ["# Gold bot", "", f"No real money, separate from the [[Scoreboard]]. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", "The Main bot's early rule on Kalshi's 15-minute gold markets. Sam said yes to it on 29 Dec 2026. How the rule did on past gold markets is on [[Gold markets]].", "", "## Its rule, locked", "",
           f"- **When:** once a minute, with {RULE['first']}, 10, 9 or {RULE['last']} minutes left. One bet per market, held to the end.", f"- **Side:** the side gold is on, when it is at least {RULE['ahead']} normal move from the target. The price is Kalshi's own gold line, which comes from Pyth.", f"- **Price:** under {100*RULE['most']:.1f}¢, so a win pays more than 1.2x.", "- Gold pauses at weekends and for a while each day, so it has fewer markets than Bitcoin.", "- Real bets can't follow it.", "",
           "## Results", "", "| Finished bets | Won | Needed to break even | Profit |", "|---|---|---|---|", f"| {n} | " + (f"{sum(r['result'] == 'won' for r in done)/n:.1%} | {sum(float(r['cost'])+fee(float(r['cost'])) for r in done)/n:.1%} | {cash(total)} |" if n else "| | |"), "", f"Don't read much into this before about {JUDGE} finished bets.", "",
           "## Latest bets", "", "| Time | Side | Price | Gap | Minutes left | Result | Profit |", "|---|---|---|---|---|---|---|"]
    out += [f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {100*float(r['cost']):.1f}¢ | ${abs(float(r['gap'])):.2f} {'above' if float(r['gap']) > 0 else 'below'} | {float(r['minutes_left']):.0f} | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} |" for r in rows[::-1][:30]]
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def run(stop=None):
    rows, mk, last, seen, looked, tried = ledger.read(CSV), None, 0, set(), 0, 0; page(rows)
    while not (stop and stop.is_set()):
        try:
            o = settings(load_config()); now = time.time()
            if now-last > 30: settle(rows); last = now
            if o["enabled"]:
                if mk and now >= mk["close_ts"]: mk = None
                if not mk and now-tried > 5: tried = now; mk = feeds.open_market(SERIES); seen = set()      # None while gold is paused
                left = (mk["close_ts"]-time.time())/60 if mk else 0; k = math.ceil(left); due = mk and RULE["last"] <= k <= RULE["first"] and k-left < .25 and k not in seen and not any(r["ticker"] == mk["ticker"] for r in rows)
                if mk and (due or now-looked > (4 if now-_asked[0] < 20 else 30)):
                    v = look(mk, o); looked = time.time()
                    if due:
                        seen.add(k); why = decide(v) and blocked(o, rows, dt.date.today())
                        if why: print(f"  GOLD BOT would buy {v['side']}, but: {why}", flush=True)
                        elif decide(v): t = bet(mk, v); rows.append(t); save(rows); print(f"  GOLD BOT buys {t['side']} x{t['contracts']} at {t['cost']}, {t['ahead']} normal moves ahead", flush=True)
        except Exception as e: print(f"  gold bot: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(2)

def start(): threading.Thread(target=run, daemon=True).start()

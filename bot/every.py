"""The Every market bot: Sam's idea of 29 Dec 2026. It bets in every Bitcoin 15-minute market, and only at a multiplier of 2x or higher. No real money; places no orders, and real bets can't follow it.

The minimum multiplier is min_multiplier in config.yaml. With 14 minutes left it buys the side whose price is low enough. If both are, the one with the better edge by the Prediction bot's chance.
Of 45 ways tested on past markets (study/every_2x.py) this lost least for $10 a bet. Waiting makes it worse: the cheap side is then a long shot. It has no loss limit, because stopping would defeat the point. Only the STOP file stops it.
Its first bets, up to the change on the night of 29 Dec, could be at any multiplier. They are kept apart in OLD."""
import csv, datetime as dt, math, threading, time
from . import feeds, ledger, predict
from .strategy import ROOT, fee, load_config, stopped
CSV, OLD, PAGE = ROOT/"data"/"every_2x_trades.csv", ROOT/"data"/"every_trades.csv", ROOT/"vault"/"Every market bot.md"
COLS = ["ticker", "entered", "rule", "side", "btc", "target", "gap", "minutes_left", "ahead", "chance", "contracts", "cost", "multiplier", "fee", "result", "settled_at", "pnl", "eager", "need"]
RULE, MAX_AGE = dict(first=14), 5
DEFAULTS = dict(enabled=False, dollars_per_trade=10, min_multiplier=2)
CHOICES = [dict(name="Normal", does="Its smallest multiplier is min_multiplier in config.yaml.", past="On past markets it lost at every minimum tried. About each day, at $10 a bet: $42 at 1.5x, $61 at 2x, $77 at 2.5x and $90 at 3x. At 2x it won 39% and needed about 42%.")]
_now = {}      # what it sees this second, for the page

def settings(cfg):
    o = {**DEFAULTS, **(cfg.get("every_bot") or {})}; o["most"] = min(.99, 1/max(1., float(o["min_multiplier"]))); return o

def called(o): return f"{float(o['min_multiplier']):g}x or more"      # each bet remembers the setting it was made at

def see(mk, btc, move, b, e, left, o):
    """Everything it goes by right now, and the side it would buy: only one that is cheap enough."""
    from .paper import fill
    gap = btc-mk["target"]; k = max(1, math.ceil(left)); f = {x: fill(b[x], o["dollars_per_trade"]) for x in ("up", "down")}; costs = {x: c if c and 0 < c < 1 else None for x, (n, c) in f.items()}; low = [x for x in f if costs[x] and costs[x] <= o["most"]+1e-9]
    p = predict.chance(gap, min(k, 14), predict.middle(b), e) if e and b["up"] and b["down"] else None; chance = dict(up=p, down=1-p) if p is not None else None; ahead = "up" if gap > 0 else "down"
    pick = None if not low else max(low, key=lambda x: chance[x]-costs[x]-fee(costs[x])) if chance else ahead if ahead in low else low[0]
    return dict(btc=btc, gap=gap, far=abs(gap)/(move*math.sqrt(k)) if move else 0, fills=f, costs=costs, pick=pick, chance=chance and pick and chance[pick])

def bet(mk, s, left, o):
    n, c = s["fills"][s["pick"]]
    return dict(ticker=mk["ticker"], entered=dt.datetime.now().astimezone().isoformat(timespec="seconds"), rule="cheap", side=s["pick"], btc=round(s["btc"], 2), target=mk["target"], gap=round(s["gap"], 2), minutes_left=round(left, 2), ahead=round(s["far"], 2), chance=round(s["chance"], 4) if s["chance"] else "", contracts=n, cost=round(c, 4), multiplier=round(1/c, 3), fee=round(n*fee(c), 4), result="", settled_at="", pnl="", eager=called(o), need="")

def extras(mk):
    """The slow part of the prediction. The Prediction bot and the page ask for the same thing, so theirs is used if it is from this minute."""
    x = predict._extras
    if x.get("ticker") == mk["ticker"] and x.get("at", 0) >= time.time()//60*60: return x["e"]
    e = predict.gather(mk)
    if e: predict._extras.update(ticker=mk["ticker"], at=time.time(), e=e)
    return e

def known(ticker, now, o, stop=None):
    """For the page: what it needs before it buys."""
    x = dict(_now)
    if x.get("ticker") != ticker or now-x["at"] > 40: return None
    s = x["s"]; left = x["left"]-(now-x["at"])/60; name = dict(up="Up", down="Down"); c = lambda v: "has no seller" if not v else f"costs {100*v:.1f}".rstrip("0").rstrip(".")+"¢"
    return dict(at=now, kind="every", state="wait", side=s["pick"] or "up", problem=stop or "", opens=0, closes=now+60*left, steps=[[left <= RULE["first"], "Time", f"{math.ceil(left)} minutes left", f"Buys from {RULE['first']} minutes left"],
        [bool(s["pick"]), "Price", f"Up {c(s['costs']['up'])}, Down {c(s['costs']['down'])}", f"Needs {100*o['most']:.1f}".rstrip("0").rstrip(".")+f"¢ or less, which pays {called(o)}"], [bool(s["pick"]), "Side", name[s["pick"]] if s["pick"] else "None yet", "The one that is cheap enough"]])

def save(rows, file=None):
    file = file or CSV; file.parent.mkdir(exist_ok=True); tmp = file.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(file); page(rows if file == CSV else ledger.read(CSV))

def settle(rows, file=None):
    changed = False
    for r in rows:
        if r["result"]: continue
        res, val = feeds.result(r["ticker"])
        if res in ("yes", "no"): ledger.settle(r, res); r["settled_at"] = val; changed = True; print(f"  EVERY MARKET BOT {r['ticker']} {r['result']} ${r['pnl']:+.2f}", flush=True)
    if changed: save(rows, file)

def missed(rows):
    """Markets since its first bet that it has no bet in: the Mac was off, or nobody was selling."""
    from .view import close_of
    t = [close_of(r["ticker"]) for r in rows]; return round((max(t)-min(t))/900)+1-len(t) if t else 0

def page(rows):
    o = settings(load_config()); cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; done = [r for r in rows if r["result"]]; old = [r for r in ledger.read(OLD) if r["result"]]; per = lambda x: 100*sum(float(r["pnl"]) for r in x)/sum(float(r["contracts"]) for r in x)
    line = lambda name, x: f"| {name} | {len(x)} | " + (f"{sum(r['result'] == 'won' for r in x)/len(x):.1%} | {sum(float(r['cost'])+fee(float(r['cost'])) for r in x)/len(x):.1%} | {per(x):+.1f}¢ | {cash(sum(float(r['pnl']) for r in x))} |" if x else "| | | |")
    head = ["| Bets at | Finished bets | Won | Needed to break even | Per contract | Profit |", "|---|---|---|---|---|---|"]
    out = ["# Every market bot", "", f"No real money, separate from the [[Scoreboard]]. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", "Sam's idea of 29 Dec 2026: bet in every single market and try its best. Later that night Sam asked for a multiplier of at least 2x.", "", "## Its rule", "", f"- One ${o['dollars_per_trade']:g} bet in every Bitcoin market, with {RULE['first']} minutes left, held to the end.",
           f"- It buys the side that costs {100*o['most']:.1f}¢ or less, so a win pays {called(o)}. If both sides do, it takes the one the [[Prediction bot]]'s chance likes better.", "- The smallest multiplier is `min_multiplier` under `every_bot` in `config.yaml`. A change counts from the next bet, and results are split by it below.", "- It never sells early and has no loss limit. Real bets can't follow it.", "",
           "## Past markets", "", "It lost at every minimum tried, on 34,903 markets from 15 Dec 2025 to 27 Dec 2026. At 2x: **-2.5¢ a contract** (-3.0 to -2.0), won 39%, needed about 42%, about $61 lost a day at $10 a bet. That was the best of 45 ways. See [[Every market test]].", "",
           "## Results", "", *head, *[line(k, [r for r in done if r["eager"] == k]) for k in sorted({r["eager"] for r in done} | {called(o)})], "", f"Markets it missed since its first bet here: {missed(rows)}. That happens if the Mac was off or nothing was cheap enough.", "",
           "## Before the change", "", "Its first bets, on the night of 29 Dec, could be at any multiplier and mostly bought sides that were nearly settled. They are not counted above or on the dashboard.", "", *head, line("Any multiplier", old), "",
           "## Latest bets", "", "| Time | Side | Price | Multiplier | Minutes left | Result | Profit |", "|---|---|---|---|---|---|---|"]
    out += [f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {100*float(r['cost']):.1f}¢ | {1/float(r['cost']):.2f}x | {float(r['minutes_left']):.0f} | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} |" for r in rows[::-1][:40]]
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def run(stop=None):
    rows, old, mk, last, looked = ledger.read(CSV), ledger.read(OLD), None, 0, 0; page(rows)
    while not (stop and stop.is_set()):
        try:
            o = settings(load_config()); now = time.time()
            if now-last > 30: settle(rows); settle(old, OLD); last = now
            if mk and now >= mk["close_ts"]: mk = None
            if o["enabled"] and not mk: mk = feeds.open_market()
            if o["enabled"] and mk and not any(r["ticker"] == mk["ticker"] for r in rows+old):
                left = (mk["close_ts"]-now)/60; due = left <= RULE["first"]
                if now-looked > (4 if due else 15) or due and looked < mk["close_ts"]-60*RULE["first"]:
                    if not mk.get("move"): mk["move"] = feeds.usual_move()
                    e = None
                    try: e = extras(mk) if due else predict.known(mk["ticker"])
                    except Exception as x: print(f"  every market bot: no prediction this time ({type(x).__name__})", flush=True)      # it can pick without one
                    btc, at = feeds.coinbase(); b = feeds.book(mk["ticker"]); now = looked = time.time(); left = (mk["close_ts"]-now)/60
                    if now-at <= MAX_AGE and left > 0:
                        s = see(mk, btc, mk["move"], b, e, left, o); _now.update(ticker=mk["ticker"], at=now, left=left, s=s)
                        if due and s["pick"] and not stopped(): t = bet(mk, s, left, o); rows.append(t); save(rows); print(f"  EVERY MARKET BOT buys {t['side']} x{t['contracts']} at {t['cost']}, {t['multiplier']}x", flush=True)
        except Exception as e: print(f"  every market bot: {type(e).__name__}: {e}", flush=True); time.sleep(3)
        time.sleep(1)

def start(): threading.Thread(target=run, daemon=True).start()

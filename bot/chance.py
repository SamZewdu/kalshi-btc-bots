"""The chance bot: a second pretend bot, built the way github.com/ryanfrigo/kalshi-ai-trading-bot (MIT) works, but tuned for BTC 15-minute markets. Written from scratch; places no orders.

Once a minute it works out the chance of Up from BTC's gap, the time left and Kalshi's own price. It buys only when that chance beats the cost by enough after fees.
It writes down every chance it gives, traded or not, so we can check whether it really knows more than Kalshi's price does."""
import csv, datetime as dt, json, math, threading, time
from . import eager, feeds, ledger, real_money
from .strategy import ROOT, load_config, fee, moves, stopped
MODEL, TRADES, LOOKS, PAGE = ROOT/"bot"/"chance_model.json", ROOT/"data"/"chance_trades.csv", ROOT/"data"/"chance_looks.csv", ROOT/"vault"/"Chance bot.md"
LEARNED = ROOT/"data"/"chance_learned.json"      # its latest monthly refresh, from bot/coach.py
WAITING = ROOT/"data"/"chance_waiting.json"      # looks at a market that hasn't finished, so a restart doesn't lose them
COLS = ["ticker","entered","side","btc","target","gap","minutes_left","chance","cost","edge","contracts","fee","result","settled_at","pnl","eager","need"]
LOOK = ["ticker","at","minutes_left","gap","normal_moves","kalshi","chance","result"]
DEFAULTS = dict(enabled=False, min_edge_cents=2, min_price_cents=30, dollars_per_trade=10, max_loss_per_day=None, max_drop_from_peak=150)
SPREAD, MAX_AGE, ENOUGH = .03, 5, 100

def facts(z, left, mid):
    """What the chance is worked out from. z is the gap in normal moves, minus when BTC is below the target; mid is Kalshi's price for Up."""
    z = max(-6, min(6, z)); t = left/10; p = max(.004, min(.996, mid)); q = math.log(p/(1-p))
    return [1, z, z*t, z*abs(z)/3, q, q*t, q*abs(q)/5]

def chance(z, left, mid, weights): return 1/(1+math.exp(-sum(a*b for a, b in zip(facts(z, left, mid), weights))))

def weights():
    """Its latest monthly refresh, or the model it started with if there is none yet."""
    try:
        w = json.loads(LEARNED.read_text())["weights"]
        if len(w) == 7 and all(type(v) in (int, float) and math.isfinite(v) for v in w): return w
    except (OSError, ValueError, KeyError, TypeError): pass
    return json.loads(MODEL.read_text())["weights"]

def settings(cfg): return {**DEFAULTS, **(cfg.get("chance_bot") or {})}

def choose(p_up, gap, up, down, o):
    """-> (side, contracts, cost, chance, edge, reason). up and down are (contracts, average cost). Only ever the side BTC is on."""
    side, (n, c), p = ("up", up, p_up) if gap > 0 else ("down", down, 1-p_up)
    if not c or not 0 < c < 1: return None, 0, 0, p, None, "nothing to buy"
    edge = p-c-fee(c)
    if c*100 <= o["min_price_cents"]: return None, n, c, p, edge, "too cheap"
    if edge*100 < o["min_edge_cents"]: return None, n, c, p, edge, "edge too small"
    return side, n, c, p, edge, ""

def blocked(o, rows, today, bot=None):
    """The loss limits. None means it may buy. Only the bot that real bets follow stops after a big drop, so the others keep collecting results."""
    if stopped(): return "stopped by the STOP file"
    x = [r for r in rows if ledger.day(r) == today]; lost = -sum(float(r["pnl"]) for r in x if r["result"])
    risk = sum(float(r["contracts"])*float(r["cost"])+float(r["fee"]) for r in x if not r["result"])
    if o["max_loss_per_day"] and lost+risk+o["dollars_per_trade"] > o["max_loss_per_day"]: return "daily loss limit"
    total = peak = 0
    for r in rows:
        if r["result"]: total += float(r["pnl"]); peak = max(peak, total)
    if bot and peak-total >= o["max_drop_from_peak"] and bot == real_money.following(): return "dropped too far from its best point"

def look(mk, left, o, weights):
    """One look at the live market. -> (the look, the trade or None, edge)"""
    from .paper import fill
    btc, at = feeds.coinbase()
    if time.time()-at > MAX_AGE: return None, None, None
    b = feeds.book(mk["ticker"])
    if not b["up"] or not b["down"]: return None, None, None
    ask, bid = b["up"][0][0], 1-b["down"][0][0]
    if ask-bid > SPREAD+1e-9 or not mk.get("move"): return None, None, None
    gap = btc-mk["target"]; mid = (ask+bid)/2; z = moves(gap, mk["move"], left)*(1 if gap > 0 else -1); p = chance(z, left, mid, weights); now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    side, n, c, ps, edge, why = choose(p, gap, fill(b["up"], o["dollars_per_trade"]), fill(b["down"], o["dollars_per_trade"]), o)
    seen = dict(ticker=mk["ticker"], at=now, minutes_left=round(left, 2), gap=round(gap, 2), normal_moves=round(z, 3), kalshi=round(mid, 4), chance=round(p, 4), result="")
    trade = dict(ticker=mk["ticker"], entered=now, side=side, btc=round(btc, 2), target=mk["target"], gap=round(gap, 2), minutes_left=round(left, 2), chance=round(ps, 4), cost=round(c, 4), edge=round(edge, 4),
                 contracts=n, fee=round(n*fee(c), 4), result="", settled_at="", pnl="", eager=eager.name("chance"), need=o["min_edge_cents"]) if side else None
    return seen, trade, edge

def write(path, cols, rows):
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(rows)
    tmp.replace(path)

def remember(looks):
    """Adds finished looks to the log."""
    new = not LOOKS.exists()
    with open(LOOKS, "a", newline="") as f:
        w = csv.DictWriter(f, LOOK)
        if new: w.writeheader()
        w.writerows(looks)

def score(looks):
    """How far off the chances were, against Kalshi's own price. 0 is perfect, 0.25 is a coin flip (the Brier score)."""
    if not looks: return None
    f = lambda k: sum((float(r[k])-(r["result"] == "yes"))**2 for r in looks)/len(looks)
    return f("chance"), f("kalshi")

def verdict(done):
    n = len(done)
    if n < ENOUGH: return f"Too early to say: {n} of {ENOUGH} finished trades."
    x = [float(r["pnl"])/float(r["contracts"]) for r in done]; m = sum(x)/n; s = (sum((v-m)**2 for v in x)/(n-1)/n)**.5
    if m-1.96*s > 0: return f"Ahead by {100*m:.1f} cents a contract, more than luck usually explains."
    return f"{'Ahead' if m > 0 else 'Behind'} by {100*abs(m):.1f} cents a contract. Luck could still explain it." if m+1.96*s > 0 else f"Losing {100*-m:.1f} cents a contract, more than bad luck usually explains."

def page(rows, last="", o=None):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; done = [r for r in rows if r["result"]]; n = len(done); looks = ledger.read(LOOKS); s = score(looks); avg = lambda f: sum(map(f, done))/n; o = o or settings(load_config())
    out = ["# Chance bot", "", f"Pretend money, separate from the [[Scoreboard]]. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", f"**{verdict(done)}**", "",
           "This bot works the way the [GitHub bot](https://github.com/ryanfrigo/kalshi-ai-trading-bot) does, tuned for BTC 15-minute markets. Its model learns again every month from the past six months: see [[Bot updates]]. Once a minute it works out the chance of Up from BTC's gap, the time left and Kalshi's own price. "
           f"It buys the side BTC is on when that chance beats the cost by at least {o['min_edge_cents']:g} cents after fees. See [[GitHub bot comparison]].", "",
           "| Finished trades | Won | It expected | Needed to break even | Profit |", "|---|---|---|---|---|",
           f"| {n} | " + (f"{avg(lambda r: r['result'] == 'won'):.1%} | {avg(lambda r: float(r['chance'])):.1%} | {avg(lambda r: float(r['cost'])+fee(float(r['cost']))):.1%} | {cash(sum(float(r['pnl']) for r in done))} |" if n else "| | | |"), "",
           "## Does it know more than Kalshi's price?", ""]
    if s: out += [f"It has given {len(looks):,} chances over {len({r['ticker'] for r in looks}):,} markets. Average miss, where lower is better: **{s[0]:.4f}** for the bot, **{s[1]:.4f}** for Kalshi's price. If the bot isn't lower, it has no real edge.", "",
                  "| It said Up had | Times | Up really won | Kalshi's price said |", "|---|---|---|---|"]
    else: out += ["Nothing finished yet."]
    for a in range(0, 100, 10) if s else ():
        x = [r for r in looks if a <= 100*float(r["chance"]) < a+10+(a == 90)]
        if x: out.append(f"| {a} to {a+10}% | {len(x)} | {sum(r['result'] == 'yes' for r in x)/len(x):.0%} | {sum(float(r['kalshi']) for r in x)/len(x):.0%} |")
    if last: out += ["", last]
    out += eager.table(rows)+["", "## Latest trades", "", "| Time | Side | Minutes left | Gap | Price | Its chance | Result | Profit |", "|---|---|---|---|---|---|---|---|"]
    for r in rows[::-1][:40]: g = float(r["gap"]); out.append(f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {float(r['minutes_left']):.0f} | {'-' if g < 0 else '+'}${abs(g):.0f} | {100*float(r['cost']):.1f}¢ | {float(r['chance']):.0%} | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} |")
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def settle(rows, looks):
    """Asks Kalshi how each unfinished market ended. Returns the looks still waiting."""
    ended = {}
    for t in {r["ticker"] for r in rows if not r["result"]} | {r["ticker"] for r in looks}:
        res, val = feeds.result(t)
        if res in ("yes", "no"): ended[t] = (res, val)
    for r in rows:
        if not r["result"] and r["ticker"] in ended: ledger.settle(r, ended[r["ticker"]][0]); r["settled_at"] = ended[r["ticker"]][1]; print(f"  CHANCE BOT {r['ticker']} {r['result']} ${r['pnl']:+.2f}", flush=True)
    over = [{**r, "result": ended[r["ticker"]][0]} for r in looks if r["ticker"] in ended]
    if ended: write(TRADES, COLS, rows)
    if over: remember(over)
    return [r for r in looks if r["ticker"] not in ended], bool(ended)

def waiting():
    try: return json.loads(WAITING.read_text())
    except (OSError, ValueError): return []

def run(stop=None):
    rows, looks, mk, checked, best, why, last, seen = ledger.read(TRADES), waiting(), None, 0, None, "", "", set(); page(rows)
    while not (stop and stop.is_set()):
        try:
            if time.time()-checked > 30:
                checked = time.time(); looks, new = settle(rows, looks)
                if new: page(rows, last); WAITING.write_text(json.dumps(looks))
            if mk is None or time.time() >= mk["close_ts"]:
                if mk and best is not None: last = f"Last market ({dt.datetime.fromtimestamp(mk['close_ts']):%-I:%M %p}): biggest edge {100*best:+.1f} cents{', ' + why if why else ''}."
                mk = None; mk = feeds.open_market(); best, why, seen = None, "", {math.ceil(r["minutes_left"]) for r in looks if mk and r["ticker"] == mk["ticker"]}
            left = (mk["close_ts"]-time.time())/60 if mk else 0; k = math.ceil(left); o = eager.edge(settings(load_config()))
            if o["enabled"] and 1 <= k <= 14 and k-left < .25 and k not in seen:       # once a minute, at the same moments it learned from
                mk["move"] = feeds.usual_move(); s, t, edge = look(mk, (mk["close_ts"]-time.time())/60, o, weights()); seen.add(k)
                if s: looks.append(s); WAITING.write_text(json.dumps(looks))
                if edge is not None: best = edge if best is None else max(best, edge)
                if t and not any(r["ticker"] == mk["ticker"] for r in rows):
                    why = blocked(o, rows, dt.date.today(), "chance") or ""
                    if not why:
                        rows.append(t); write(TRADES, COLS, rows); real_money.follow("chance", t); page(rows, last)
                        print(f"  CHANCE BOT buys {t['side']} x{t['contracts']} at {t['cost']}: chance {t['chance']:.1%}, edge {100*t['edge']:.1f} cents", flush=True)
        except Exception as e: print(f"  chance bot: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(2)

def start(): threading.Thread(target=run, daemon=True).start()

"""The Every market bot: Sam's idea of 29 Dec 2026. It bets in every Bitcoin 15-minute market and picks the best moment it can find. No real money; places no orders, and real bets can't follow it.

It tries its good reasons first: the Prediction bot's edge, then the Main bot's early and late rules. If none comes, it buys a side that is nearly settled, or in the last minute the side Bitcoin is on.
The order was picked from about 40 ways tested on past markets (study/every_market.py). It is locked, so every bet tests the same thing. It has no loss limit, because stopping would defeat the point. Only the STOP file stops it."""
import csv, datetime as dt, math, threading, time
from . import feeds, ledger, predict
from .strategy import ROOT, fee, load_config, stopped
CSV, PAGE = ROOT/"data"/"every_trades.csv", ROOT/"vault"/"Every market bot.md"
COLS = ["ticker", "entered", "rule", "side", "btc", "target", "gap", "minutes_left", "ahead", "chance", "contracts", "cost", "multiplier", "fee", "result", "settled_at", "pnl", "eager", "need"]
RULE = dict(edge=.02, early=(11, 8), ahead=1, cheap=1/1.2, late=(5, 1), dollars=300, sure=.95, sure_from=7, last=1)
WHY = dict(prediction="Its own chance beat the price", early="Main's early rule", late="Main's late rule", sure="A side was nearly settled", last="Last minute, nothing better came")
DEFAULTS = dict(enabled=False, dollars_per_trade=10); SPREAD, MAX_AGE = .03, 5
CHOICES = [dict(name="Normal", does="Its settings are locked, so every bet tests the same rule.", past="On past markets it made about 0.2¢ a contract after fees, which is break-even: the likely range is 0.0¢ to +0.5¢. It was the best of about 40 ways, so expect a bit less.")]
_now = {}      # what it sees this second, for the page

def settings(cfg): return {**DEFAULTS, **(cfg.get("every_bot") or {})}

def pick(k, tick, s):
    """The first reason that fits, best first. -> (reason, side) or None. k is whole minutes left, tick is True just after a full minute: the rules look then, as in the test. s is what see() returns."""
    ok, side, cost = s["spread"] <= SPREAD+1e-9, s["side"], s["costs"][s["side"]]
    if tick and ok and s["edge"] is not None and s["edge"] >= RULE["edge"]: return "prediction", s["better"]
    if tick and ok and cost and s["far"] >= RULE["ahead"]:
        if RULE["early"][1] <= k <= RULE["early"][0] and cost < RULE["cheap"]: return "early", side
        if RULE["late"][1] <= k <= RULE["late"][0] and abs(s["gap"]) >= RULE["dollars"] and cost >= RULE["cheap"]: return "late", side
    top = max(("up", "down"), key=lambda x: s["costs"][x] or 0)
    if k <= RULE["sure_from"] and (s["costs"][top] or 0) >= RULE["sure"]: return "sure", top
    if k <= RULE["last"] and cost: return "last", side
    return None

def see(mk, btc, move, b, e, k, o):
    """Everything it goes by right now."""
    from .paper import fill
    gap = btc-mk["target"]; f = {x: fill(b[x], o["dollars_per_trade"]) for x in ("up", "down")}; costs = {x: c if c and 0 < c < 1 else None for x, (n, c) in f.items()}; both = b["up"] and b["down"]
    best = predict.choose(predict.chance(gap, k, predict.middle(b), e), f["up"], f["down"]) if both and e and k >= 1 else None
    return dict(btc=btc, gap=gap, side="up" if gap > 0 else "down", far=abs(gap)/(move*math.sqrt(max(k, 1))) if move else 0, move=move, fills=f, costs=costs, spread=b["up"][0][0]+b["down"][0][0]-1 if both else 9, better=best and best[0], chance=best and best[3], edge=best and best[4])

def bet(mk, s, why, side, left):
    n, c = s["fills"][side]; mine = why == "prediction"
    return dict(ticker=mk["ticker"], entered=dt.datetime.now().astimezone().isoformat(timespec="seconds"), rule=why, side=side, btc=round(s["btc"], 2), target=mk["target"], gap=round(s["gap"], 2), minutes_left=round(left, 2), ahead=round(s["far"], 2), chance=round(s["chance"], 4) if mine else "", contracts=n, cost=round(c, 4), multiplier=round(1/c, 3), fee=round(n*fee(c), 4), result="", settled_at="", pnl="", eager="Normal", need="")

def extras(mk):
    """The slow part of the prediction. The Prediction bot and the page ask for the same thing, so theirs is used if it is from this minute."""
    x = predict._extras
    if x.get("ticker") == mk["ticker"] and x.get("at", 0) >= time.time()//60*60: return x["e"]
    e = predict.gather(mk)
    if e: predict._extras.update(ticker=mk["ticker"], at=time.time(), e=e)
    return e

def known(ticker, now, stop=None):
    """For the page: each reason it could buy for, met or not."""
    x = dict(_now)
    if x.get("ticker") != ticker or now-x["at"] > 40: return None
    s, k, c = x["s"], x["k"], lambda v: "nobody sells" if not v else f"{100*v:.1f}".rstrip("0").rstrip(".")+"¢"; top = max(("up", "down"), key=lambda y: s["costs"][y] or 0); name = dict(up="Up", down="Down"); far = f"Bitcoin is {s['far']:.1f} normal moves {'above' if s['gap'] > 0 else 'below'}, {name[s['side']]} costs {c(s['costs'][s['side']])}"
    steps = [[s["edge"] is not None and s["edge"] >= RULE["edge"], "Own chance", "Not known yet" if s["edge"] is None else f"{name[s['better']]}: {100*s['edge']:+.1f}¢ after the fee", f"Needs +{100*RULE['edge']:g}¢ or more"],
             [k in range(RULE["early"][1], RULE["early"][0]+1) and s["far"] >= RULE["ahead"] and bool(s["costs"][s["side"]]) and s["costs"][s["side"]] < RULE["cheap"], "Early rule", far, f"From {RULE['early'][0]} to {RULE['early'][1]} minutes left: {RULE['ahead']} normal move, under {c(RULE['cheap'])}"],
             [k <= RULE["sure_from"] and (s["costs"][top] or 0) >= RULE["sure"], "Nearly settled", f"{name[top]} costs {c(s['costs'][top])}", f"From {RULE['sure_from']} minutes left: {c(RULE['sure'])} or more. In the last minute it buys anyway"]]
    return dict(at=now, kind="every", state="wait", steps=steps, side=s["side"], problem=stop or "", opens=0, closes=now+60*x["left"])

def save(rows):
    CSV.parent.mkdir(exist_ok=True); tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV); page(rows)

def settle(rows):
    changed = False
    for r in rows:
        if r["result"]: continue
        res, val = feeds.result(r["ticker"])
        if res in ("yes", "no"): ledger.settle(r, res); r["settled_at"] = val; changed = True; print(f"  EVERY MARKET BOT {r['ticker']} {r['result']} ${r['pnl']:+.2f}", flush=True)
    if changed: save(rows)

def missed(rows):
    """Markets since its first bet that it has no bet in: the Mac was off, or nobody was selling."""
    from .view import close_of
    t = [close_of(r["ticker"]) for r in rows]; return round((max(t)-min(t))/900)+1-len(t) if t else 0

def page(rows):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; done = [r for r in rows if r["result"]]; per = lambda x: 100*sum(float(r["pnl"]) for r in x)/sum(float(r["contracts"]) for r in x)
    line = lambda name, x: f"| {name} | {len(x)} | " + (f"{sum(r['result'] == 'won' for r in x)/len(x):.1%} | {sum(float(r['cost'])+fee(float(r['cost'])) for r in x)/len(x):.1%} | {per(x):+.1f}¢ | {cash(sum(float(r['pnl']) for r in x))} |" if x else "| | | |")
    out = ["# Every market bot", "", f"No real money, separate from the [[Scoreboard]]. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", "Sam's idea of 29 Dec 2026: bet in every single market and try its best. It is there to compare with the bots that wait for a good moment.", "", "## Its rule, locked", "", "One $10 bet in every Bitcoin market, held to the end. It takes the first of these that comes:", "",
           f"1. **Its own chance:** the [[Prediction bot]]'s chance beats the price and the fee by {100*RULE['edge']:g}¢.", f"2. **Main's early rule:** {RULE['early'][0]} to {RULE['early'][1]} minutes left, at least {RULE['ahead']} normal move from the target, under {100*RULE['cheap']:.1f}¢.", f"3. **Main's late rule:** {RULE['late'][0]} to {RULE['late'][1]} minutes left, at least ${RULE['dollars']} and {RULE['ahead']} normal move, {100*RULE['cheap']:.1f}¢ or more.",
           f"4. **A side that is nearly settled:** from {RULE['sure_from']} minutes left, a side that costs {100*RULE['sure']:.0f}¢ or more.", "5. **The last minute:** the side Bitcoin is on, at any price.", "", "It never sells early and has no loss limit. Real bets can't follow it.", "",
           "## Past markets", "", "34,903 markets, 15 Dec 2025 to 27 Dec 2026, after fees: **+0.22¢ a contract** (-0.03 to +0.47), about $2.50 a day at $10 a bet, worst fall $420. That is break-even. It was picked as the best of about 40 ways, so expect a bit less. In 6% of the markets the test found no price to buy at, because the result was already clear. The test saw prices once a minute. Live, it checks the nearly settled side every few seconds, so it can differ a little.", "", "Buying Bitcoin's side in every market with 10 minutes left lost 1.2¢ a contract, or $18 a day. Waiting for a reason is what saves it.", "",
           "## Results", "", "| Why it bought | Finished bets | Won | Needed to break even | Per contract | Profit |", "|---|---|---|---|---|---|", line("**All**", done), *[line(v, [r for r in done if r["rule"] == k]) for k, v in WHY.items()], "", f"Markets it missed since its first bet: {missed(rows)}. That happens if the Mac was off or nobody was selling.", "",
           "## Latest bets", "", "| Time | Side | Why | Price | Minutes left | Result | Profit |", "|---|---|---|---|---|---|---|"]
    out += [f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {WHY[r['rule']]} | {100*float(r['cost']):.1f}¢ | {float(r['minutes_left']):.0f} | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} |" for r in rows[::-1][:40]]
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def run(stop=None):
    rows, mk, last, seen, looked = ledger.read(CSV), None, 0, set(), 0; page(rows)
    while not (stop and stop.is_set()):
        try:
            o = settings(load_config()); now = time.time()
            if now-last > 30: settle(rows); last = now
            if mk and now >= mk["close_ts"]: mk = None
            if o["enabled"] and not mk: mk = feeds.open_market(); seen = set()
            if o["enabled"] and mk and not any(r["ticker"] == mk["ticker"] for r in rows):
                left = (mk["close_ts"]-time.time())/60; k = math.ceil(left); tick = k <= 14 and k-left < .25 and k not in seen
                if tick or time.time()-looked > (2 if k <= RULE["sure_from"] else 15):
                    if tick or not mk.get("move"): mk["move"] = feeds.usual_move()
                    e = None
                    try: e = extras(mk) if tick else predict.known(mk["ticker"])
                    except Exception as x: print(f"  every market bot: no prediction this minute ({type(x).__name__})", flush=True)      # the other reasons still work
                    btc, at = feeds.coinbase(); b = feeds.book(mk["ticker"]); now = looked = time.time(); left = (mk["close_ts"]-now)/60
                    if now-at <= MAX_AGE and left > 0:
                        if tick: seen.add(k)
                        s = see(mk, btc, mk["move"], b, e, k, o); _now.update(ticker=mk["ticker"], at=now, k=k, left=left, s=s); x = None if stopped() else pick(k, tick, s)
                        if x: t = bet(mk, s, *x, left); rows.append(t); save(rows); print(f"  EVERY MARKET BOT buys {t['side']} x{t['contracts']} at {t['cost']}: {WHY[t['rule']]}", flush=True)
        except Exception as e: print(f"  every market bot: {type(e).__name__}: {e}", flush=True); time.sleep(3)
        time.sleep(1)

def start(): threading.Thread(target=run, daemon=True).start()

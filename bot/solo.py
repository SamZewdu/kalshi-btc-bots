"""The solo bot: the candidate to run on its own one day. Pretend money; places no orders.

It is the main rule at Normal, the only rule that made about 2 cents a contract both on the markets the settings search learned from and in its final exam (study/evolve.py, study/exam.py).

It uses Coinbase's price and decides once a minute, just after each full minute, because that is how the search measured past markets.
Its rule is frozen here on purpose. Every bet then tests the same thing, and the pass marks below mean something. A new rule should be a new bot."""
import csv, datetime as dt, math, threading, time
from . import feeds, ledger, real_money
from .chance import blocked
from .strategy import ROOT, fee, load_config
CSV, PAGE = ROOT/"data"/"solo_trades.csv", ROOT/"vault"/"Solo bot.md"
COLS = ["ticker", "entered", "rule", "side", "btc", "target", "gap", "minutes_left", "ahead", "trend1", "trend15", "trend60", "contracts", "cost", "multiplier", "fee", "result", "settled_at", "pnl", "eager", "need"]
RULE = dict(first=11, last=8, ahead=1, most=1/1.2)      # minutes left, normal moves, price per contract (a multiplier above 1.2x)
DEFAULTS = dict(enabled=False, dollars_per_trade=10, max_loss_per_day=None, max_drop_from_peak=150)
SPREAD, MAX_AGE = .03, 5
BETS, CENTS = 300, 0      # pass marks: this many finished bets, and the low end of the likely range above this many cents a contract
CHOICES = [dict(name="Normal", does="Its settings are locked, so every bet tests the same rule.", past="On past markets: 4 to 8 bets a day, made about 2¢ a contract after fees, also in the final exam. Luck could still explain it.")]

def settings(cfg): return {**DEFAULTS, **(cfg.get("solo_bot") or {})}

def trends(past, price, now):
    """BTC's normal move, and how far it moved over the last 1, 15 and 60 minutes, in normal moves, plus and minus for up and down. None if a price is missing."""
    ends = {round(p[0]): p[1] for p in past}; at = math.floor(now/60)*60; move = feeds.usual_move(past); out = {}
    for n in (1, 15, 60):
        was = ends.get(at-60*n) or ends.get(at-60*n-60)
        if not was or not move: return None
        out[n] = (price-was)/(move*math.sqrt(n))
    return dict(move=move, by=out)

def checks(gap, left, t, cost):
    """What it needs before it buys the side BTC is on. All of them must be true."""
    s = 1 if gap > 0 else -1; far = abs(gap)/(t["move"]*math.sqrt(left)) if left > 0 else 0; r = {n: s*v for n, v in t["by"].items()}
    return dict(far=far, trend=r, time_ok=RULE["last"]-1 < left <= RULE["first"], gap_ok=far >= RULE["ahead"], price_ok=bool(cost) and 0 < cost < RULE["most"])

def happy(c): return all(v for k, v in c.items() if k.endswith("_ok"))

def look(mk, o):
    """One look at the live market. Returns the bet, or None."""
    from .paper import fill
    btc, at = feeds.coinbase(); now = time.time()
    if now-at > MAX_AGE: return None
    t = trends(feeds.minutes(), btc, now); b = feeds.book(mk["ticker"]); left = (mk["close_ts"]-time.time())/60; gap = btc-mk["target"]
    if not t or not gap or not b["up"] or not b["down"] or b["up"][0][0]+b["down"][0][0]-1 > SPREAD+1e-9: return None
    side = "up" if gap > 0 else "down"; n, cost = fill(b[side], o["dollars_per_trade"]); c = checks(gap, left, t, cost)
    if not happy(c): return None
    return dict(ticker=mk["ticker"], entered=dt.datetime.now().astimezone().isoformat(timespec="seconds"), rule="solo", side=side, btc=round(btc, 2), target=mk["target"], gap=round(gap, 2), minutes_left=round(left, 2), ahead=round(c["far"], 2),
                trend1=round(c["trend"][1], 2), trend15=round(c["trend"][15], 2), trend60=round(c["trend"][60], 2), contracts=n, cost=round(cost, 4), multiplier=round(1/cost, 3), fee=round(n*fee(cost), 4), result="", settled_at="", pnl="", eager="Normal", need=round(RULE["ahead"]*t["move"]*math.sqrt(left), 2))

def marks(rows, o):
    """The pass marks it has to meet before real money is worth talking about: [met or not, what, where it stands]."""
    done = [r for r in rows if r["result"]]; n = len(done); x = [float(r["pnl"])/float(r["contracts"]) for r in done]; m = sum(x)/n if n else 0; s = (sum((v-m)**2 for v in x)/(n-1)/n)**.5 if n > 1 else 0; low, high = 100*(m-1.96*s), 100*(m+1.96*s); total = peak = drop = 0
    for r in done: total += float(r["pnl"]); peak = max(peak, total); drop = max(drop, peak-total)
    late = x[-100:]; last = 100*sum(late)/len(late) if late else 0
    return [[n >= BETS, f"At least {BETS} finished bets", f"{n} so far"], [n >= BETS and low > CENTS, "A profit that luck doesn't explain: the whole likely range is above zero", f"{100*m:+.1f}¢ a contract, likely range {low:+.1f} to {high:+.1f}" if n >= 30 else "too early to say"],
            [n >= BETS and last > 0, "Its latest 100 bets also made money", f"{last:+.1f}¢ a contract" if n >= 100 else "too early to say"], [n >= BETS and drop < o["max_drop_from_peak"], f"Never fell ${o['max_drop_from_peak']:g} below its best point", f"biggest fall so far ${drop:.2f}"]]

def save(rows):
    tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV); page(rows)

def settle(rows):
    changed = False
    for r in rows:
        if r["result"]: continue
        res, val = feeds.result(r["ticker"])
        if res in ("yes", "no"): ledger.settle(r, res); r["settled_at"] = val; changed = True; print(f"  SOLO BOT {r['ticker']} {r['result']} ${r['pnl']:+.2f}", flush=True)
    if changed: save(rows)

def page(rows):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; o = settings(load_config()); done = [r for r in rows if r["result"]]; n = len(done); m = marks(rows, o)
    out = ["# Solo bot", "", f"Pretend money, separate from the [[Scoreboard]]. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "",
           "The candidate to run on its own one day. It is the main rule at Normal, because no rule the machine search found did better in the final exam. See [[Settings search]].", "", "## Its rule, locked", "",
           f"- **When:** once a minute, with {RULE['first']}, 10, 9 or {RULE['last']} minutes left. One bet per market.", f"- **Side:** the side BTC is on, when Coinbase's price is at least {RULE['ahead']} normal move from the target.", f"- **Price:** under {100*RULE['most']:.1f}¢, so a win pays more than 1.2x.", "- It has no slider. It also writes down BTC's last 1, 15 and 60 minutes at each bet, so later searches can learn from them.", "",
           "## Results", "", "| Finished bets | Won | Needed to break even | Profit |", "|---|---|---|---|", f"| {n} | " + (f"{sum(r['result'] == 'won' for r in done)/n:.1%} | {sum(float(r['cost'])+fee(float(r['cost'])) for r in done)/n:.1%} | {cash(sum(float(r['pnl']) for r in done))} |" if n else "| | |"), "",
           "## Pass marks before real money", "", *[f"- [{'x' if ok else ' '}] {what} ({how})" for ok, what, how in m], "", "**All met.** Real money is now worth talking about, and it's still the owner's decision." if all(x[0] for x in m) else "Not ready. All four have to be ticked first, on new markets only.", "",
           (f"It stops for the day before it can lose more than ${o['max_loss_per_day']:g}, and" if o["max_loss_per_day"] else "It has no daily loss stop, the same as in its tests on past markets. It")+f" stops for good if it falls ${o['max_drop_from_peak']:g} below its best point, but only while real bets follow it.", "", "## Latest bets", "", "| Time | Side | Minutes left | Gap | Price | Result | Profit |", "|---|---|---|---|---|---|---|"]
    for r in rows[::-1][:40]: g = float(r["gap"]); out.append(f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {float(r['minutes_left']):.0f} | {'-' if g < 0 else '+'}${abs(g):.0f} | {100*float(r['cost']):.1f}¢ | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} |")
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def run(stop=None):
    rows, mk, last, seen = ledger.read(CSV), None, 0, set(); page(rows)
    while not (stop and stop.is_set()):
        try:
            if time.time()-last > 30: settle(rows); last = time.time()
            if mk is None or time.time() >= mk["close_ts"]: mk = None; mk = feeds.open_market(); seen = set()
            left = (mk["close_ts"]-time.time())/60 if mk else 0; k = math.ceil(left); o = settings(load_config())
            if o["enabled"] and RULE["last"] <= k <= RULE["first"] and k-left < .25 and k not in seen and not any(r["ticker"] == mk["ticker"] for r in rows):
                t = look(mk, o); seen.add(k); why = t and blocked(o, rows, dt.date.today(), "solo")
                if why: print(f"  SOLO BOT would buy {t['side']}, but: {why}", flush=True)
                elif t: rows.append(t); save(rows); real_money.follow("solo", t); print(f"  SOLO BOT buys {t['side']} x{t['contracts']} at {t['cost']}, {t['ahead']} normal moves ahead", flush=True)
        except Exception as e: print(f"  solo bot: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(2)

def start(): threading.Thread(target=run, daemon=True).start()

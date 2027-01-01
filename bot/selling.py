"""The two selling switches every bot has on its card at http://localhost:8777: cash out (take a profit) and sell early (save part of a losing bet), each with its own level.

Cash out: sell as soon as that gives back this many times what the bet cost, fees included. Sell early: sell once a buyer offers this part of the price paid, or less. Both start switched off, except sell early on the two EV bots.
The Main bot, the two EV bots and the Polymarket bot sell inside their own loop. For every other bot the sales are kept here, in data/early_sales.csv, and its own records keep showing what holding made.
So the tests, the pass marks and the evidence check never change because of a switch. No real money here. If real bets copy a bot, its real copy is sold when the bot sells (bot/real_money.py)."""
import csv, datetime as dt, json, threading, time
from . import feeds, ledger
from .strategy import ROOT, fee
FILE, CSV, PAGE = ROOT/"data"/"selling.json", ROOT/"data"/"early_sales.csv", ROOT/"vault"/"Selling switches.md"
COLS = ["bot", "ticker", "side", "entered", "cost", "contracts", "level", "why", "sold_at", "sold_left", "sold_price", "pnl"]
START = dict(cash=dict(on=False, at=1.205), early=dict(on=False, at=.5)); EARLY = ("ev", "wide")
BOUNDS = dict(cash=(1.01, 10), early=(.05, .95)); HIGHEST = .99      # it cashes out here at the latest, for a bet whose own level would be above it
OWN, LAST, _lock = ("main", "ev", "wide", "poly"), 5, threading.Lock()      # the bots that sell in their own loop. Nothing is sold in the last seconds

# ---- the switches
def start_level(bot): return {k: dict(v, on=v["on"] or k == "early" and bot in EARLY) for k, v in START.items()}
def _good(k, v): return isinstance(v, dict) and type(v.get("on")) is bool and type(v.get("at")) in (int, float) and BOUNDS[k][0] <= v["at"] <= BOUNDS[k][1]
def _read():
    try: x = json.loads(FILE.read_text())
    except (OSError, ValueError): return {}
    return x if isinstance(x, dict) else {}

def level(bot):
    """{"cash": {"on", "at"}, "early": {"on", "at"}}. Anything missing or unreadable counts as how it started."""
    x = _read().get(bot); x = x if isinstance(x, dict) else {}; return {k: dict(on=x[k]["on"], at=x[k]["at"]) if _good(k, x.get(k)) else v for k, v in start_level(bot).items()}

def save(bot, cash, early):
    from .view import BOTS
    if bot not in [k for k, *_ in BOTS] or not _good("cash", cash) or not _good("early", early): raise ValueError("no such bot or level")
    with _lock:
        x = _read(); x[bot] = {k: dict(on=v["on"], at=round(v["at"], 4)) for k, v in (("cash", cash), ("early", early))}
        FILE.parent.mkdir(exist_ok=True); tmp = FILE.with_suffix(".tmp"); tmp.write_text(json.dumps(x)); tmp.replace(FILE)
    return x[bot]

def any_on(v): return v["cash"]["on"] or v["early"]["on"]
def word(v): return f"{v['cash']['at'] if v['cash']['on'] else 0:g}/{v['early']['at'] if v['early']['on'] else 0:g}" if any_on(v) else ""      # like "1.205/0.5", kept with each sale

# ---- when to sell
def cash_at(paid, times, charge=fee):
    """The lowest whole cent that gives back `times` what a contract cost with its fee, after the fee for selling. 99 cents at most, and None if even that would be a loss."""
    return next((c/100 for c in range(1, 100) if c/100-charge(c/100) >= times*paid-1e-9), HIGHEST if HIGHEST-charge(HIGHEST) > paid else None)

def offer(r, book):
    """(the best price a buyer offers for this side, what the whole bet would get per contract or None if there aren't enough buyers)."""
    from .stops import worth
    asks = book["down" if r["side"] == "up" else "up"]; return (round(1-asks[0][0], 4) if asks else 0), worth(asks, float(r["contracts"]))

def sale(r, book, v, left, charge=fee):
    """What this open bet gets if it sells now, or None if neither switch asks for it. left: minutes."""
    if r["result"] or not any_on(v) or left*60 < LAST or float(r["contracts"] or 0) <= 0: return None
    top, price = offer(r, book); n, cost, paid_fee = float(r["contracts"]), float(r["cost"]), float(r.get("fee") or 0)
    if not price or top <= 0: return None
    goal = cash_at(cost+paid_fee/n, v["cash"]["at"], charge) if v["cash"]["on"] else None
    why = "cash" if goal and price >= goal-1e-9 else "early" if v["early"]["on"] and top <= v["early"]["at"]*cost+1e-9 else None
    return why and dict(left=round(left, 2), price=round(price, 4), pnl=round(n*(price-charge(price)-cost)-paid_fee, 2), why=why)

def main_sale(t):
    """For the Main bot's own loop: the same answer for its latest bet. It asks Kalshi only while a switch is on and the bet is open."""
    from .view import close_of
    if t["result"] or not any_on(v := level("main")): return None
    return sale(t, feeds.book(t["ticker"]), v, (close_of(t["ticker"])-time.time())/60)

WAITS = ("ev", "wide", "favorite", "limit")      # these buy with a waiting offer, so buying costs them no fee
def says(v, bot="", hold="It holds to the end."):
    """The switches in plain words."""
    out = []; paid = .5+(0 if bot in WAITS else fee(.5))
    if v["cash"]["on"]: out.append(f"It cashes out as soon as selling gives back {v['cash']['at']:g}x what the bet cost, fees included. A 50¢ bet sells at about {100*cash_at(paid, v['cash']['at']):.0f}¢. If that would take more than {100*HIGHEST:.0f}¢, it sells at {100*HIGHEST:.0f}¢, as long as that's a profit.")
    if v["early"]["on"]: out.append(f"It sells early when a buyer offers {100*v['early']['at']:g}% of the price it paid, or less, to save the rest.")
    return " ".join(out+["Otherwise it holds to the end."]) if out else hold

# ---- the bots whose sales are kept here
def books():
    """{bot: its bets, with the names used here}. An offer counts once it's known how much of it was bought."""
    from . import chance, dip, every, gold, limit, predict, side, solo, solofilter, winners; from .favorite import favorite
    tests = lambda k: [r for r in ledger.read(side.CSV) if r["test"] == k]; lim = lambda: [{**r, "entered": r["signal_at"], "cost": r["limit_price"], "contracts": r["filled"], "pnl": r["limit_pnl"], "fee": 0} for r in ledger.read(limit.CSV) if r["seconds_to_fill"] and float(r["filled"] or 0) > 0]
    return dict(chance=lambda: ledger.read(chance.TRADES), coinbase=lambda: tests("coinbase"), late98=lambda: tests("late98"), middle=lambda: tests("middle"), limit=lim, dip=lambda: [r for r in ledger.read(dip.CSV) if r["entered"]], solo=lambda: ledger.read(solo.CSV), filter=lambda: ledger.read(solofilter.CSV), predict=lambda: ledger.read(predict.CSV), every=lambda: ledger.read(every.CSV), gold=lambda: ledger.read(gold.CSV), winners=lambda: ledger.read(winners.CSV), favorite=lambda: ledger.read(favorite.CSV))

key = lambda bot, r: (bot, r["ticker"], r["side"])
def sold(): return {key(r["bot"], r): r for r in ledger.read(CSV)}

def apply(bot, rows, done, pnl="pnl"):
    """The bot's bets with its early sales filled in, for the page. Copies: the records stay as they are."""
    out = []
    for r in rows:
        s = done.get(key(bot, r))
        if s:
            n = float(r.get("contracts") or s["contracts"]); part = max(0, n-float(s["contracts"]))/n if n else 0; end = r["result"]; made = float(s["pnl"])      # part: bought after the sale, when an offer was still filling. It held
            r = {**r, "result": "sold", pnl: round(made+(part*float(r[pnl]) if end else 0), 2), "would": end, "hold_pnl": r[pnl] if end else "", **{k: s[k] for k in ("sold_at", "sold_left", "sold_price")}, "sold_why": s["why"]}
        out.append(r)
    return out

def look(now, read=None, book=None):
    """One look at every open bet of a bot with a switch on. Returns the new sales, already saved."""
    from .view import close_of
    read, book = read or books(), book or feeds.book; have, seen, new = sold(), {}, []
    for bot, get in read.items():
        v = level(bot)
        if not any_on(v): continue
        for r in get()[-3:]:
            left = (close_of(r["ticker"])-now)/60
            if r["result"] or left <= 0 or key(bot, r) in have: continue
            if r["ticker"] not in seen: seen[r["ticker"]] = book(r["ticker"])
            x = sale(r, seen[r["ticker"]], v, left)
            if x: new.append(dict(bot=bot, level=word(v), why=x["why"], sold_at=dt.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds"), sold_left=x["left"], sold_price=x["price"], pnl=x["pnl"], **{k: r[k] for k in ("ticker", "side", "entered", "cost", "contracts")}))
    if new:
        rows = ledger.read(CSV)+new; CSV.parent.mkdir(exist_ok=True); tmp = CSV.with_suffix(".tmp")
        with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
        tmp.replace(CSV)
    return new

def page(every):
    """Every bot's switches, and what its sales made next to holding. every: the page's bets, at each bot's own account size."""
    from .view import BOTS
    d = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; s = lambda v, t: f"{t} ({'on' if v['on'] else 'off'})"; out = ["# Selling switches", "", f"No real money. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", "Each bot can cash out a winning bet or sell a losing one early. You switch both on its card at http://localhost:8777, and set the levels there. Real bets sell when the bot they copy sells.", "",
        "| Bot | Cash out at | Sell early at | Bets sold | Selling made | Holding those would have made |", "|---|---|---|---|---|---|"]
    for k, name, _ in BOTS:
        v = level(k); x = [b for b in every if b["bot"] == k and b["result"] == "sold" and b["would"]]; out.append(f"| {name} | {s(v['cash'], '%gx' % v['cash']['at'])} | {s(v['early'], '%g%%' % (100*v['early']['at']))} | {len(x)} | {d(sum(b['pnl'] for b in x)) if x else ''} | {d(sum(b['held'] for b in x)) if x else ''} |")
    out += ["", "- **Cash out at 1.205x:** sells once that gives back 1.205 times what the bet cost, fees included.", "- **Sell early at 50%:** sells once a buyer offers half of the price paid, or less.", "- The Main bot also sells when Bitcoin is about to cross the target, see [[Stop loss test]]. Those sales are in its row.", "- The amounts are at each bot's own account size, see [[Bot accounts]].", "- Most bots' own pages keep showing what holding every bet made, so their tests stay fair.", ""]
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out))

def run(stop=None):
    from . import real_money
    while not (stop and stop.is_set()):
        try:
            for s in look(time.time()): real_money.sell(s["bot"], s, s["sold_price"]); print(f"  {s['bot'].upper()} sold {s['side']} at {s['sold_price']}, paid {float(s['cost']):.3f} ${s['pnl']:+.2f} ({'cashed out' if s['why'] == 'cash' else 'sold early'})", flush=True)      # a real copy of this bet is sold too
        except Exception as e: print(f"  selling: {type(e).__name__}: {e}", flush=True); time.sleep(max(5, feeds.told_to_wait(e)))
        time.sleep(2)

def start(): threading.Thread(target=run, daemon=True).start()

"""The positive EV bot: offers to buy a little under the fair price and waits for someone to sell to it. No real money; places no orders.

Fair price: between Kalshi's best buy and sell offers, closer to the seller when more contracts are waiting to buy. It keeps one offer on Up and one on Down, only while Bitcoin is calm.
When Coinbase jumps it pulls both and waits, because offers that stay up then get filled by people who already know the new price.
An offer counts as filled only after everyone already waiting at that price, judged from Kalshi's real trades. Taking an offer costs a fee; waiting doesn't.
The buying rule is locked, so every bet tests the same thing. Each bet also notes the price a minute later.
Since 1 Jan 2027 it can sell before the end, at the two levels in config.yaml: cash_out (a profit) and sell_early (a loss). Each bet still notes what holding, and only selling early, would have made."""
import collections, csv, datetime as dt, math, sys, threading, time
from . import feeds, ledger, stops
from .chance import blocked
from .limit import filled
from .strategy import ROOT, fee, load_config
KEY, TITLE, CSV, PAGE = "ev_bot", "Positive EV bot", ROOT/"data"/"ev_trades.csv", ROOT/"vault"/"Positive EV bot.md"
TWINS, EXTRA = [], None      # bot/ev_wide.py and bot/favorite.py add copies of this code here, with other numbers. EXTRA adds lines to a page
COLS = ["ticker", "entered", "side", "btc", "target", "gap", "minutes_left", "fair", "cost", "contracts", "offered", "queue_ahead", "waited", "fee", "later", "stop_price", "stop_pnl", "result", "settled_at", "pnl", "eager", "exit", "sold_at", "sold_left", "sold_price", "would", "hold_pnl"]      # exit: the selling levels when it bought, empty for a bet it always holds
DEFAULTS = dict(enabled=False, dollars_per_trade=5, max_loss_per_day=None, max_drop_from_peak=150, cash_out=None, sell_early=None)
RULE = dict(first=14, last=3, edge=.005, keep=(.002, .02), low=.10, high=.90, jump=1, over=10, wait=30)      # minutes left; how far under fair to offer; when an offer still fits; price range; a jump is this many usual minute moves within `over` seconds, then it waits
HIGHEST = .99      # it cashes out here at the latest, for a bet whose own level would be above it
SPREAD, MAX_AGE, LAG, DRAIN, EXPIRES = .03, 10, .5, 3, 10      # LAG: a real offer needs a moment to arrive or go away. EXPIRES: it lapses if the bot goes silent
JUDGE = 300      # finished price checks before the page gives a verdict
CHOICES = [dict(name="Normal", does="Its settings are locked, so every bet tests the same rule.", past="On past markets, simpler offers like these made between -1.9¢ and +0.3¢ a contract. Waiting out the jumps is the new part.")]
_now = {}      # what it's doing this second, for the page

def settings(cfg): return {**DEFAULTS, **(cfg.get(KEY) or {})}

def quote(b):
    """(best buy offer, best sell offer, fair price) for Up, or None if one side is empty."""
    if not b["up"] or not b["down"]: return None
    ask, sellers = b["up"][0]; bid, buyers = round(1-b["down"][0][0], 4), b["down"][0][1]; return bid, ask, bid+(ask-bid)*(buyers/(buyers+sellers) if buyers+sellers else .5)

def offer_at(fair):
    """The highest whole cent at least RULE["edge"] under fair."""
    return math.floor(round(100*(fair-RULE["edge"]), 6))/100

def exits(o):
    """The two selling levels as one word, like "1.205/0.5", or "" when it holds to the end."""
    a, b = o.get("cash_out"), o.get("sell_early"); return f"{float(a or 0):g}/{float(b or 0):g}" if a or b else ""

def cash_at(cost, times):
    """The lowest whole cent that gives back `times` what it paid, after Kalshi's fee for selling. Never below break-even."""
    return next((c/100 for c in range(1, 100) if c/100-fee(c/100) >= max(1, times)*cost-1e-9 and c/100 <= HIGHEST), HIGHEST)

def sale(r, b, o):
    """What a buyer pays a contract right now, if that is a price to sell this bet at. Otherwise None."""
    asks = b["down" if r["side"] == "up" else "up"]; top = 1-asks[0][0] if asks else 0; cost = float(r["cost"]); price = stops.worth(asks, float(r["contracts"]))
    if not r.get("exit") or not price or top <= 0: return None
    return price if o.get("sell_early") and top <= float(o["sell_early"])*cost+1e-9 or o.get("cash_out") and price >= cash_at(cost, float(o["cash_out"]))-1e-9 else None

def cashed(r): return round(float(r["contracts"])*(float(r["stop_price"])-float(r["cost"])-fee(float(r["stop_price"]))), 2)

class Desk:
    """The offers in one market. It only does the sums: prices and trades come in, new and changed bets go out."""
    def __init__(s, mk): s.mk, s.offers, s.trades, s.past, s.calm_at, s.looked, s.fetched = mk, {}, {}, collections.deque(), 0, None, 0
    def jumped(s, btc, move, now):
        """True while Bitcoin is moving fast, and for 30 seconds after."""
        s.past.append((now, btc))
        while s.past[0][0] < now-RULE["over"]: s.past.popleft()
        if max(abs(btc-p) for _, p in s.past) >= RULE["jump"]*move: s.calm_at = now+RULE["wait"]
        return now < s.calm_at
    def pull(s, now):
        for f in s.offers.values(): f["end"] = min(f["end"], now+LAG)
    def fills(s, rows, now, exit=""):
        """Turns real trades into fills. An offer is forgotten only once every trade from its time is in."""
        out = []
        for side, f in list(s.offers.items()):
            n = filled([t for t in s.trades.values() if f["start"] < t["at"] <= f["end"]], side, f["price"], f["queue"], f["want"])
            if n > 0 and not f["row"]:
                f["row"] = dict(dict.fromkeys(COLS, ""), ticker=s.mk["ticker"], entered=dt.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds"), side=side, btc=round(s.past[-1][1], 2), target=s.mk["target"], gap=round(s.past[-1][1]-s.mk["target"], 2), minutes_left=round((s.mk["close_ts"]-now)/60, 2),
                                fair=round(f["fair"], 4), cost=f["price"], offered=f["want"], queue_ahead=f["queue"], waited=round(now-f["start"], 1), fee=0, eager="Normal", contracts=0, exit=exit); rows.append(f["row"])
            if n > 0 and n != f["row"]["contracts"]: f["row"]["contracts"] = n; out.append(f["row"])
            if n >= f["want"] or s.fetched > f["end"]+DRAIN: del s.offers[side]
        return out
    def step(s, now, btc, age, b, rows, o, stop=None):
        """One look. Returns the bets that changed."""
        mk, q, left = s.mk, quote(b), (s.mk["close_ts"]-now)/60
        if s.looked and now-s.looked > EXPIRES: s.pull(s.looked+EXPIRES); s.past.clear()
        s.looked = now; fast = s.jumped(btc, mk["move"], now); changed = s.fills(rows, now, exits(o)); mine = [r for r in rows if r["ticker"] == mk["ticker"]]
        watched = now-s.past[0][0] >= RULE["over"]/2      # it has to see a few seconds of Bitcoin before it can call it calm
        problem = stop or (f"Coinbase's price is {age:.0f} seconds old" if age > MAX_AGE else "Nobody is offering on one side" if not q else "Kalshi's buy and sell prices are too far apart" if q[1]-q[0] > SPREAD+1e-9 else "")
        open_ = RULE["last"] <= left <= RULE["first"]; ok = open_ and not problem and not fast and watched
        s.place(now, q, b, ok, mine, o)
        for r in mine:
            price = None if r["result"] else sale(r, b, o); f = s.offers.get(r["side"])
            if price and f and f["row"] is r: f["end"] = min(f["end"], now+LAG)      # part of its offer is still up, so that comes down first
            elif price: ledger.sell(r, dict(price=round(price, 4), left=round(left, 2), pnl=round(float(r["contracts"])*(price-fee(price)-float(r["cost"])), 2))); changed.append(r)
            if r["result"] and r["result"] != "sold" or not q: continue      # the notes go on after a sale, to compare with
            since = now-feeds.iso(r["entered"]); mid = (q[0]+q[1])/2; sell = q[0] if r["side"] == "up" else 1-q[1]
            if r["later"] == "" and 60 <= since <= 90: r["later"] = round(mid if r["side"] == "up" else 1-mid, 4); changed.append(r)
            if r["stop_price"] == "" and 0 < sell <= float(r["cost"])/2: r["stop_price"] = round(sell, 4); changed.append(r)
        _now.clear(); _now.update(ticker=mk["ticker"], at=now, fair=q and round(q[2], 4), problem=problem, calm=not fast and watched, calm_at=s.calm_at if fast else None, jump=round(RULE["jump"]*mk["move"], 2),
                                  offers=[dict(side=k, price=f["price"]) for k, f in s.offers.items() if f["end"] == math.inf])
        return changed
    def place(s, now, q, b, ok, mine, o):
        """Which offers go up and which come down."""
        for side in ("up", "down"):
            f = s.offers.get(side); fair = q and (q[2] if side == "up" else 1-q[2])
            if f and (not ok or not RULE["keep"][0] <= fair-f["price"] <= RULE["keep"][1]): f["end"] = min(f["end"], now+LAG)
            elif not f and ok and not any(r["side"] == side for r in mine):
                p = offer_at(fair); others = b["down" if side == "up" else "up"]
                if RULE["low"] <= p <= RULE["high"]: s.offers[side] = dict(price=p, fair=fair, queue=round(sum(n for x, n in others if abs(1-x-p) < 1e-6), 2), want=round(o["dollars_per_trade"]/p, 2), start=now+LAG, end=math.inf, row=None)

def known(ticker): x = dict(_now); return x if x.get("ticker") == ticker and time.time()-x["at"] < 15 else None

def fetch(desks):
    """Adds the trades since the last look, for every bot with an offer up. If one look fails, the next reaches back to the last good one."""
    t0, cur, start = time.time(), None, lambda d: min(f["start"] for f in d.offers.values()); back = min(max(d.fetched, start(d)) for d in desks)
    while True:
        j = feeds._get(feeds.KALSHI+"/markets/trades", ticker=desks[0].mk["ticker"], min_ts=int(back-5), limit=1000, **({"cursor": cur} if cur else {}))
        for t in j["trades"]:
            for d in desks: d.trades[t["trade_id"]] = {**t, "at": feeds.iso(t["created_time"])}
        cur = j.get("cursor")
        if not cur or not j["trades"]: break
    for d in desks: d.fetched = t0; first = start(d); d.trades = {k: t for k, t in d.trades.items() if t["at"] > first-1}

def save(rows):
    CSV.parent.mkdir(exist_ok=True); tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV); page(rows)

def settle(rows):
    changed, ended = False, {t: feeds.result(t) for t in {r["ticker"] for r in rows if ledger.waiting(r)}}
    for r in rows:
        res, val = ended.get(r["ticker"], (None, None))
        if not ledger.waiting(r) or res not in ("yes", "no"): continue
        ledger.finish(r, res); r["settled_at"] = val; r["stop_pnl"] = cashed(r) if r["stop_price"] != "" else held(r); changed = True; print(f"  {TITLE.upper()} {r['ticker']} {r['side']} {r['result']} ${r['pnl']:+.2f}", flush=True)
    if changed: save(rows)

def held(r): return r["hold_pnl"] if r["result"] == "sold" else r["pnl"]      # what the bet makes without selling

def selling(rows):
    """The finished bets that could be sold, and what they made: as it did, held to the end, and only selling early."""
    x = [r for r in rows if r.get("exit") and not ledger.waiting(r)]; total = lambda f: round(sum(float(f(r)) for r in x), 2)
    return dict(n=len(x), cashed=sum(r["result"] == "sold" and float(r["sold_price"]) > float(r["cost"]) for r in x), cut=sum(r["result"] == "sold" and float(r["sold_price"]) <= float(r["cost"]) for r in x), did=total(lambda r: r["pnl"]), hold=total(held), stop=total(lambda r: r["stop_pnl"]))

def levels(o):
    """The selling rule in plain words."""
    a, b = o.get("cash_out"), o.get("sell_early"); out = []
    if a: out.append(f"It cashes out as soon as selling gives back {float(a):g}x what it paid, after Kalshi's fee. A bet at 50¢ sells at {100*cash_at(.5, float(a)):.0f}¢. A bet that would need more than {100*HIGHEST:.0f}¢ sells at {100*HIGHEST:.0f}¢.")
    if b: out.append(f"It sells early when a buyer offers {100*float(b):g}% of what it paid or less, to save the rest.")
    return " ".join(out+["Otherwise it holds to the end."]) if out else "It holds every bet to the end."

def drift(rows):
    """(checks, average cents the price stood above what it paid a minute later, low, high). Two bets in one market move together, so markets are counted, not bets."""
    x = collections.defaultdict(list)
    for r in rows:
        if r["later"] != "": x[r["ticker"]].append(100*(float(r["later"])-float(r["cost"])))
    n = sum(map(len, x.values()))
    if not n: return 0, 0, 0, 0
    m = sum(map(sum, x.values()))/n; k = len(x); e = 1.96*math.sqrt(sum(sum(v-m for v in g)**2 for g in x.values())*k/max(1, k-1))/n; return n, m, m-e, m+e

def verdict(rows):
    n, m, lo, hi = drift(rows)
    if n < JUDGE: return f"Too early to say. It needs {JUDGE} checks and has {n}."
    return "**Failed.** The price is usually lower a minute after it buys, so it gets the bad side of its trades." if m < 0 else "**Passed so far.** The price is reliably higher a minute after it buys." if lo > 0 else "**Not clear yet.** The price is slightly higher a minute after it buys, but luck could explain it."

def page(rows):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; done = [r for r in rows if not ledger.waiting(r)]; n = len(done); k, m, lo, hi = drift(rows); total = lambda key: sum(float(r[key]) for r in done); per = lambda x: 100*sum(float(r["pnl"]) for r in x)/sum(float(r["contracts"]) for r in x)
    sides = collections.Counter(r["ticker"] for r in done); one, both = ([r for r in done if (sides[r["ticker"]] == 2) == w] for w in (False, True)); hit = [r for r in done if r["stop_price"] != ""]; o = settings(load_config())
    out = ["# "+TITLE, "", f"No real money. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", "It offers to buy a little under the fair price and waits for someone to sell to it. The idea came from a video comment. The design came from [[Lessons from five bot repos]].", "",
           "## Its rule, locked", "", "- **Fair price:** between Kalshi's best buy and sell offers, closer to the seller when more contracts are waiting to buy.",
           f"- **Offers:** one on Up and one on Down, each at the highest whole cent that is at least {100*RULE['edge']:g}¢ under fair. ${o['dollars_per_trade']:g} each, so at most ${2*o['dollars_per_trade']:g} a market.", f"- **When:** {RULE['first']} to {RULE['last']} minutes left, at prices from {100*RULE['low']:.0f}¢ to {100*RULE['high']:.0f}¢.",
           f"- **Only while Bitcoin is calm:** if Coinbase moves as much in {RULE['over']} seconds as it normally does in a minute, it pulls both offers and waits {RULE['wait']} seconds.", "- **A fill counts** only after everyone already waiting at that price, judged from Kalshi's real trades. Waiting offers pay no fee.", f"- **Selling:** {levels(o)} Bets from before 1 Jan 2027 were all held.", "",
           "## Is it getting the bad side of its trades?", "", "The first thing to watch, because it gives an answer long before wins and losses do.", "", verdict(rows), ""]
    if k: out += [f"One minute after it buys, the price stands **{m:+.2f}¢** from what it paid" + (f" (likely range {lo:+.2f} to {hi:+.2f})" if k >= 30 else "") + f", over {k} checks.", ""]
    if EXTRA: out += EXTRA(rows)
    out += ["## Results", "", "| | Bets | Won | Needed to break even | Per contract | Profit |", "|---|---|---|---|---|---|"]
    out += [f"| {name} | {len(x)} | " + (f"{sum(map(ledger.right, x))/len(x):.1%} | {sum(float(r['cost']) for r in x)/len(x):.1%} | {per(x):+.1f}¢ | {cash(sum(float(r['pnl']) for r in x))} |" if x else "| | | |") for name, x in (("All", done), ("Only one side filled", one), ("Both sides filled", both))]
    z = selling(rows)
    if z["n"]: out += ["", "## Is selling better than holding?", "", f"Every finished bet since it can sell: {z['n']}. It cashed out {z['cashed']} and sold {z['cut']} early. Won, above, counts a sold bet as won if its side won in the end.", "", "| | Profit |", "|---|---|", f"| What it did | {cash(z['did'])} |", f"| Only selling at half, no cashout | {cash(z['stop'])} |", f"| Holding every bet to the end | {cash(z['hold'])} |"]
    out += ["", "## Would only selling at half have helped?", "", "On every bet so far, old and new: sell as soon as the price a buyer offers falls to half of what it paid, and pay the selling fee.", "", "| | Profit |", "|---|---|", f"| Hold to the end | {cash(sum(float(held(r)) for r in done)) if n else ''} |", f"| Stop at half the price | {cash(total('stop_pnl')) if n else ''} |", "",
            f"The stop would have sold {len(hit)} of {n} bets. {sum(map(ledger.right, hit))} of those went on to win." if n else "Nothing finished yet.", "", "## Latest bets", "", "| Time | Side | Minutes left | Fair | Paid | A minute later | Filled | Result | Profit | Only selling at half |", "|---|---|---|---|---|---|---|---|---|---|"]
    c = lambda v: f"{100*float(v):.1f}¢" if v != "" else ""
    for r in rows[::-1][:40]: out.append(f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {float(r['minutes_left']):.0f} | {c(r['fair'])} | {c(r['cost'])} | {c(r['later'])} | {float(r['contracts'])/float(r['offered']):.0%} | {'sold at '+c(r['sold_price']) if r['result'] == 'sold' else r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} | {cash(float(r['stop_pnl'])) if not ledger.waiting(r) else ''} |")
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def run(stop=None, me=None):
    """One loop for this bot and its twins, so they decide on the same prices at the same moment."""
    bots = [me or sys.modules[__name__], *TWINS]; rows, desks, mk, last = {b: [{**dict.fromkeys(COLS, ""), **r} for r in ledger.read(b.CSV)] for b in bots}, {}, None, 0
    for b in bots: b.page(rows[b])
    while not (stop and stop.is_set()):
        try:
            if time.time()-last > 30:
                last = time.time()
                for b in bots: b.settle(rows[b])
            cfg = load_config(); o = {b: b.settings(cfg) for b in bots}; live = [b for b in bots if o[b]["enabled"] or b in desks and desks[b].offers]
            if not live: time.sleep(5); continue
            if mk is None or time.time() >= mk["close_ts"]: desks, mk = {}, None; mk = feeds.open_market(); desks = {b: b.Desk(mk) for b in bots} if mk else {}
            if mk:
                if time.time()-mk.get("move_at", 0) > 60: mk["move"] = feeds.usual_move(); mk["move_at"] = time.time()
                up = [desks[b] for b in live if desks[b].offers]
                if up: fetch(up)
                btc, at = feeds.coinbase(); book = feeds.book(mk["ticker"]); now = time.time()
                for b in live:
                    why = blocked(o[b], [r for r in rows[b] if r["ticker"] != mk["ticker"]], dt.date.today())
                    new = desks[b].step(now, btc, now-at, book, rows[b], o[b], "It's switched off" if not o[b]["enabled"] else why and (why[0].upper()+why[1:]))
                    if new: b.save(rows[b])
                    for r in new:
                        if r["result"] == "sold" and abs(now-feeds.iso(r["sold_at"])) < 3: print(f"  {b.TITLE.upper()} sold {r['side']} at {r['sold_price']}, paid {r['cost']} ${float(r['pnl']):+.2f}", flush=True)
                        elif not r["result"] and r["later"] == "" and r["stop_price"] == "": print(f"  {b.TITLE.upper()} has {r['side']} x{r['contracts']} of {r['offered']} at {r['cost']}, fair was {r['fair']}", flush=True)
        except Exception as e: print(f"  positive EV bot: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(2)

def start(): threading.Thread(target=run, daemon=True).start()

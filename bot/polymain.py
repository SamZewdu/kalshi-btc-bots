"""The Polymarket bot: makes the Main bot's bets on Polymarket US instead of Kalshi. No real money; places no orders, needs no account, and real bets can't follow it.

It reads the Main bot's own list of bets. When Main buys, it buys the same side of the same 15 minutes at Polymarket's offers, and when Main sells early, it sells too.
Without an account Polymarket shows a new picture of its offers only every 30 seconds. An older picture would let it buy at a price from before Main decided, so it always waits for the first one made after that.
Both sites settle on the same Bitcoin price, but this goes by Polymarket's own answer."""
import csv, datetime as dt, threading, time
from . import feeds, ledger, selling
from .strategy import ROOT, load_config
KEY, CSV, PAGE = "polymarket_bot", ROOT/"data"/"polymarket_trades.csv", ROOT/"vault"/"Polymarket bot.md"
COLS = ["ticker", "entered", "rule", "side", "target", "gap", "minutes_left", "contracts", "cost", "fee", "main_at", "main_cost", "waited", "result", "settled_at", "pnl", "eager", "need", "sold_at", "sold_left", "sold_price", "would", "hold_pnl", "sold_why", "why"]      # why: only for a bet of Main's it missed
DEFAULTS = dict(enabled=False, dollars_per_trade=10, fee_rate=.0695)      # Polymarket US charges bots this rate, and people who tap in its app .11 (its fee page, 31 Dec 2026)
LATE, EVERY, LAST = 75, 30.6, 5      # seconds: after this long a bet of Main's is missed; how long a picture lasts; no trades this close to the end
CHOICES = [dict(name="Follows Main", does="It has no settings of its own. When the Main bot's slider moves, this bot follows.", past="")]
EMPTY, OLD = "nobody was selling that side", "no new prices came in time"
_now = {}      # what it's doing, for the page

def settings(cfg): return {**DEFAULTS, **(cfg.get(KEY) or {})}
def charge(p, o): return o["fee_rate"]*p*(1-p)
def close_of(ticker): from .view import close_of as f; return f(ticker)
def bought(rows): return [r for r in rows if r["result"] != "missed"]

def buy(t, taken, book, o):
    """The same bet as Main's at Polymarket's offers, or None if there isn't enough on offer."""
    from .paper import fill
    n, c = fill(book[t["side"]], o["dollars_per_trade"])
    if not c or not 0 < c < 1: return None
    return {**dict.fromkeys(COLS, ""), **{k: t.get(k, "") for k in ("ticker", "rule", "side", "target", "gap", "eager", "need")}, "entered": dt.datetime.fromtimestamp(taken).astimezone().isoformat(timespec="seconds"), "minutes_left": round((close_of(t["ticker"])-taken)/60, 2),
            "contracts": n, "cost": round(c, 4), "fee": round(n*charge(c, o), 4), "main_at": t["entered"], "main_cost": t["cost"], "waited": round(taken-feeds.iso(t["entered"]), 1)}

def sale(r, taken, book, o):
    """What selling the whole bet makes at this picture's prices, or None if nobody buys that much. It pays a second fee."""
    from .stops import worth
    n, p = float(r["contracts"]), worth(book["down" if r["side"] == "up" else "up"], float(r["contracts"]))
    return None if p is None or p < .01 else dict(left=round((close_of(r["ticker"])-taken)/60, 2), price=round(p, 4), pnl=round(n*(p-charge(p, o)-float(r["cost"]))-float(r["fee"]), 2))

class Desk:
    """Decides what to do from Main's bets and Polymarket's pictures. ask(close) gives a picture: (when the offers were true, when the picture was made, the offers), or None."""
    def __init__(s, ask, begun): s.ask, s.begun, s.due, s.empty = ask, begun, 0, set()
    def step(s, rows, main, now, o):
        """One look. Returns the rows that changed."""
        have, out = {r["ticker"]: r for r in rows}, []; ends = lambda t: close_of(t["ticker"])-LAST; buys, sales = [], []
        for t in main[-3:]:
            r, at = have.get(t["ticker"]), feeds.iso(t["entered"])
            if r is None and at >= s.begun-LATE:
                if now-at > LATE or now > ends(t) or t["result"]: r = {**dict.fromkeys(COLS, ""), **{k: t.get(k, "") for k in ("ticker", "entered", "rule", "side", "target", "gap", "minutes_left", "eager")}, "main_at": t["entered"], "main_cost": t["cost"], "result": "missed", "why": EMPTY if t["ticker"] in s.empty else OLD}; rows.append(r); out.append(r)
                else: buys.append(t)
            elif r and not r["result"] and t["result"] == "sold" and now < ends(t): sales.append((r, feeds.iso(t["sold_at"])))
        v = selling.level("poly"); held = [r for r in rows[-3:] if not r["result"] and now < ends(r) and r not in [x for x, _ in sales]] if selling.any_on(v) else []      # its own two switches
        _now.update(at=now, waiting={t["ticker"]: "buy" for t in buys} | {r["ticker"]: "sell" for r, _ in sales})
        if not buys and not sales and not held or now < s.due: return out
        s.due = now+10; newest = max([t["ticker"] for t in buys]+[r["ticker"] for r, _ in sales]+[r["ticker"] for r in held], key=close_of); p = s.ask(close_of(newest))
        if not p: return out
        taken, made, book = p; s.due = max(now+2, made+EVERY)
        for t in buys:
            if t["ticker"] != newest or taken < feeds.iso(t["entered"]): continue
            r = buy(t, taken, book, o)
            if r: rows.append(r); out.append(r)
            else: s.empty.add(newest)
        for r, at in sales:
            if r["ticker"] == newest and taken >= at and (x := sale(r, taken, book, o)): ledger.sell(r, x); r["sold_at"] = dt.datetime.fromtimestamp(taken).astimezone().isoformat(timespec="seconds"); out.append(r)
        for r in held:
            if r["ticker"] == newest and taken >= feeds.iso(r["entered"]) and (x := selling.sale(r, book, v, (close_of(newest)-taken)/60, lambda p: charge(p, o))): ledger.sell(r, x); r["sold_at"] = dt.datetime.fromtimestamp(taken).astimezone().isoformat(timespec="seconds"); out.append(r)
        return out

def settle(rows, now):
    """Goes by Polymarket's own answer, which comes a few minutes after the end."""
    changed = False
    for r in rows:
        if r["result"] == "missed" or not ledger.waiting(r) or now < close_of(r["ticker"])+60: continue
        res = feeds.poly_result(close_of(r["ticker"]))
        if res: ledger.finish(r, res); r["settled_at"] = dt.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds"); changed = True; print(f"  POLYMARKET BOT {r['ticker']} {r['side']} {r['result']} ${float(r['pnl']):+.2f}", flush=True)
    return changed

def known(ticker, main, rows, stop=None):
    """For the page: is it waiting for Main, waiting for a price, or did it miss this one?"""
    t, r = (next((x for x in y if x["ticker"] == ticker), None) for y in (main, rows)); fresh = time.time()-_now.get("at", 0) < 15
    return dict(kind="poly", phase="missed" if r and r["result"] == "missed" else "price" if t and not r else "main", side=t and t["side"], why=r and r["why"], main_price=t and float(t["cost"]), problem=stop or _now.get("problem") or ("" if fresh else "It hasn't looked in the past seconds"))

def together(rows, main):
    """The finished bets both made: [(this bot's row, Main's row)]."""
    m = {t["ticker"]: t for t in main if t["result"]}; return [(r, m[r["ticker"]]) for r in bought(rows) if r["result"] and r["ticker"] in m]

def save(rows):
    CSV.parent.mkdir(exist_ok=True); tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV); page(rows)

def page(rows):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; c = lambda v: f"{100*float(v):.1f}¢" if v != "" else ""; o = settings(load_config()); both = together(rows, ledger.read()); n = len(both); mine = bought(rows)
    out = ["# Polymarket bot", "", f"No real money. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", "It makes the Main bot's bets on Polymarket US instead of Kalshi, to see which site is the better place for them. Sam asked for it on 31 Dec 2026.", "",
           "## How it works", "", "- **Same bets:** when the Main bot buys, it buys the same side of the same 15 minutes on Polymarket. When Main sells early, it sells too. "+selling.says(selling.level("poly"), "poly", ""), "- **The price:** Polymarket's real offers. Without an account they are renewed only every 30 seconds, so it buys at the first ones made after Main bought. That can be better or worse than Main's moment.",
           f"- **The fee:** {o['fee_rate']:g} × price × (1 − price) a contract, what Polymarket charges bots. Kalshi's is 0.07.", "- **The result:** Polymarket's own.", "", "## Next to the Main bot, on the same bets", "", "| | Bets | Average price | Fees | Profit |", "|---|---|---|---|---|"]
    for name, x, k in (("Polymarket", [a for a, _ in both], "entered"), ("Kalshi (Main bot)", [b for _, b in both], "entered")): out.append(f"| {name} | {n} | {c(sum(float(r['cost']) for r in x)/n)} | ${sum(float(r['fee']) for r in x):.2f} | {cash(sum(float(r['pnl']) for r in x))} |" if n else f"| {name} | 0 | | | |")
    out += ["", f"It missed {len(rows)-len(mine)} of Main's {len(rows)} bets. In {sum(r['why'] == EMPTY for r in rows)} of those, nobody on Polymarket was selling that side. That happens near the end, when a side is almost certain: prices there go in whole cents, so nothing fits between 99¢ and $1."] if rows else []
    out += ["", "Both are at about $10 a bet. A few bets can't settle which is better. That takes a few hundred.", "", "## Latest bets", "", "| Time | Side | Paid here | Main paid | Seconds later | Result | Profit | Main's profit |", "|---|---|---|---|---|---|---|---|"]; m = {t["ticker"]: t for t in ledger.read()}
    for r in rows[::-1][:40]: t = m.get(r["ticker"], {}); out.append(f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {c(r['cost'])} | {c(r['main_cost'])} | {float(r['waited']):.0f} | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} | {cash(float(t['pnl'])) if t.get('result') else ''} |" if r["result"] != "missed" else f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | | {c(r['main_cost'])} | | missed, {r['why']} | | {cash(float(t['pnl'])) if t.get('result') else ''} |")
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def run(stop=None):
    rows, desk, last, off = ledger.read(CSV), Desk(feeds.poly_book, time.time()), 0, False; page(rows)
    while not (stop and stop.is_set()):
        rest = 2
        try:
            now, o = time.time(), settings(load_config())
            if now-last > 30:
                last = now
                if settle(rows, now): save(rows)
            if not o["enabled"]: off = True; time.sleep(5); continue
            if off: desk.begun, off = now+LATE, False      # switched on again: only bets from now on
            new = desk.step(rows, ledger.read(), now, o); _now["problem"] = ""
            if new: save(rows)
            for r in new: print("  POLYMARKET BOT "+(f"missed {r['ticker']}: {r['why']}" if r["result"] == "missed" else f"sold {r['ticker']} at {r['sold_price']} ${float(r['pnl']):+.2f}" if r["result"] == "sold" else f"has {r['side']} x{r['contracts']} at {r['cost']}, Main paid {r['main_cost']}"), flush=True)
        except Exception as e: _now["problem"] = "Polymarket isn't answering"; rest = max(5, feeds.told_to_wait(e)); print(f"  Polymarket bot: {type(e).__name__}: {e}", flush=True)
        time.sleep(rest)

def start(): threading.Thread(target=run, daemon=True).start()

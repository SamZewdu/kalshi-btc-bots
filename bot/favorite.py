"""The Favorite bot: waits with an offer at the best buying price on the favorite, instead of buying at once. No real money; places no orders.

The rule comes from AstroTick, one of the bots in botforkalshi.com's catalog. On past markets it made between +0.1¢ and +1.7¢ a contract, depending on how often an offer gets filled, and only live offers can show that.
It is a third copy of bot/ev.py's own code, so fills are counted the same way: only after everyone already waiting at that price. bot/ev.py runs it in the same loop, on the same prices."""
import datetime as dt, importlib.util, math
from . import ev
from .strategy import ROOT, load_config
_spec = importlib.util.spec_from_file_location("bot._favorite", ev.__file__); favorite = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(favorite)
favorite.BOT, favorite.KEY, favorite.TITLE, favorite.CSV, favorite.PAGE = "favorite", "favorite_bot", "Favorite bot", ROOT/"data"/"favorite_trades.csv", ROOT/"vault"/"Favorite bot.md"
favorite.DEFAULTS = {**ev.DEFAULTS, "dollars_per_trade": 10}
favorite.RULE = RULE = dict(first=14, last=2, low=.70, high=.90, move=.02, jump=1000, over=10, wait=0)      # minutes left; the favorite's price; it makes a new offer once the best price is this far away; it doesn't stop for jumps, because the rule it copies doesn't
favorite.CHOICES = [dict(name="Normal", does="Its settings are locked, so every bet tests the same rule.", past="On past markets this made between +0.1¢ and +1.7¢ a contract, depending on how often an offer gets filled.")]

class Desk(favorite.Desk):
    def place(s, now, q, b, ok, mine, o):
        """One offer at the best buying price of the side at 70 to 90¢. One bet per market."""
        for side in ("up", "down"):
            f = s.offers.get(side); best, queue = (None, 0) if not q else (q[0], b["down"][0][1]) if side == "up" else (round(1-q[1], 4), b["up"][0][1]); fits = best is not None and RULE["low"]-1e-9 <= best <= RULE["high"]+1e-9
            if f and (not ok or not fits or abs(best-f["price"]) >= RULE["move"]-1e-9): f["end"] = min(f["end"], now+favorite.LAG)
            elif not f and ok and fits and not mine and not s.offers:
                s.offers[side] = dict(price=best, fair=q[2] if side == "up" else 1-q[2], queue=round(queue, 2), want=round(o["dollars_per_trade"]/best, 2), start=now+favorite.LAG, end=math.inf, row=None)
favorite.Desk = Desk

def page(rows):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; done = [r for r in rows if r["result"]]; n = len(done); size = sum(float(r["contracts"]) for r in done); k, m, lo, hi = ev.drift(rows); o = favorite.settings(load_config()); c = lambda v: f"{100*float(v):.1f}¢" if v != "" else ""
    out = ["# Favorite bot", "", f"No real money. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", "It waits with an offer on the favorite instead of buying at once. The rule comes from AstroTick, see [[Bot catalog review]].", "",
           "## Its rule, locked", "", f"- **Which side:** the one whose best buying price is {100*RULE['low']:.0f} to {100*RULE['high']:.0f}¢.", f"- **The offer:** ${o['dollars_per_trade']:g} at that best buying price. Once the best price is {100*RULE['move']:.0f}¢ away, it makes a new offer at the back of the line.",
           f"- **When:** {RULE['first']} to {RULE['last']} minutes left, one bet per market.", "- **A fill counts** only after everyone already waiting at that price, judged from Kalshi's real trades. Waiting offers pay no fee.", "- It holds every bet to the end.", "",
           "## Results", "", "| Bets | Won | Needed to break even | Per contract | Profit |", "|---|---|---|---|---|",
           f"| {n} | {sum(r['result'] == 'won' for r in done)/n:.1%} | {sum(float(r['cost']) for r in done)/n:.1%} | {100*sum(float(r['pnl']) for r in done)/size:+.1f}¢ | {cash(sum(float(r['pnl']) for r in done))} |" if n else "| 0 | | | | |", ""]
    if k: out += [f"One minute after it buys, the price stands {m:+.2f}¢ from what it paid" + (f" (likely range {lo:+.2f} to {hi:+.2f})" if k >= 30 else "") + f", over {k} checks. If that stays below zero, it gets the bad side of its trades.", ""]
    out += ["On past markets it made between +0.1¢ and +1.7¢ a contract. An edge that small needs thousands of bets to prove, so the price a minute later is the first thing to watch.", "", "## Latest bets", "", "| Time | Side | Minutes left | Paid | A minute later | Filled | Result | Profit |", "|---|---|---|---|---|---|---|---|"]
    for r in rows[::-1][:40]: out.append(f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {float(r['minutes_left']):.0f} | {c(r['cost'])} | {c(r['later'])} | {float(r['contracts'])/float(r['offered']):.0%} | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} |")
    favorite.PAGE.parent.mkdir(exist_ok=True); favorite.PAGE.write_text("\n".join(out)+"\n")
favorite.page = page
ev.TWINS.append(favorite)

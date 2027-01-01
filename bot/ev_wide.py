"""The Wide EV bot: the Positive EV bot with one difference, it offers at least 2.5¢ under the fair price in place of 0.5¢. No real money; places no orders. Sam said yes to it on 29 Dec 2026.

It is a second copy of bot/ev.py's own code with other numbers, so the two can never drift apart. bot/ev.py runs both in one loop, on the same prices at the same moment."""
import importlib.util
from . import ev, feeds, ledger
from .strategy import ROOT
_spec = importlib.util.spec_from_file_location("bot._ev_wide", ev.__file__); wide = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(wide)
wide.BOT, wide.KEY, wide.TITLE, wide.CSV, wide.PAGE = "wide", "ev_wide_bot", "Wide EV bot", ROOT/"data"/"ev_wide_trades.csv", ROOT/"vault"/"Wide EV bot.md"
wide.RULE = {**ev.RULE, "edge": .025, "keep": tuple(round(x+.02, 3) for x in ev.RULE["keep"])}      # everything else is the same
wide.CHOICES = [dict(name="Normal", does="Its settings are locked, so every bet tests the same rule.", past="On past markets, simpler offers 2¢ and 3¢ under the middle price lost between 0.8¢ and 1.9¢ a contract. Waiting out the jumps is the new part.")]

def since(rows, first): return [r for r in rows if not ledger.waiting(r) and feeds.iso(r["entered"]) >= first]

def compare(a=None, b=None):
    """The two bots over the same time: from the first bet of the Wide one."""
    a, b = ledger.read(ev.CSV) if a is None else a, ledger.read(wide.CSV) if b is None else b
    if not b: return []
    first = min(feeds.iso(r["entered"]) for r in b); out = []
    for name, x in (("0.5¢ under (Positive EV bot)", since(a, first)), ("2.5¢ under (Wide EV bot)", since(b, first))):
        n = sum(float(r["contracts"]) for r in x); k, m, lo, hi = ev.drift(x); out.append(dict(name=name, bets=len(x), won=sum(map(ledger.right, x)), cents=100*sum(float(r["pnl"]) for r in x)/n if n else 0, profit=round(sum(float(r["pnl"]) for r in x), 2), checks=k, later=m, lo=lo, hi=hi))
    return out

def table(rows):
    x = compare(b=rows); out = ["## Next to the Positive EV bot", "", "Both see the same prices at the same moment. Only the distance under the fair price differs. This counts from the Wide EV bot's first bet.", ""]
    if not x: return out+["No bets yet.", ""]
    return out+["| Offers | Finished bets | Won | Per contract | Profit | Price a minute later, against what it paid |", "|---|---|---|---|---|---|"]+[f"| {r['name']} | {r['bets']} | {r['won']} | {r['cents']:+.1f}¢ | {'-' if r['profit'] < 0 else '+'}${abs(r['profit']):,.2f} | " + (f"{r['later']:+.2f}¢ over {r['checks']} checks" if r["checks"] else "") + " |" for r in x]+[""]
wide.EXTRA = table
ev.TWINS.append(wide)

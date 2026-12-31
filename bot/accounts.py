"""Each bot's own account: it starts with $10, bets 10% of what it has, and is topped back up to $10 whenever it falls below that. No real money.

The bots write every bet down at one fixed size (dollars_per_trade in config.yaml), so that tests and the evidence check can compare them. This file never changes those records.
It replays them in the order they happened, old and new alike, and works out what each bet would have been at 10% of the account at that moment."""
import datetime as dt
from .strategy import ROOT
PAGE, DEFAULTS = ROOT/"vault"/"Bot accounts.md", dict(start_dollars=10, bet_percent=10)

def settings(cfg):
    o = {**DEFAULTS, **(cfg.get("bot_accounts") or {})}; return dict(start=max(.01, float(o["start_dollars"])), share=min(100, max(0, float(o["bet_percent"])))/100)

def replay(bets, o):
    """bets: dicts with at, end (None while it's open), paid (what a whole bet cost in the records), pnl, and part (an offer that is half a bet has .5).
    -> how much to scale each bet by, in the same order, and the account: now, added, profit. A bet's size only counts what had finished before it. Bets that end together are counted together."""
    cash, added, profit, open_, scale = o["start"], 0, 0, [], [0]*len(bets)
    def finish(until):
        nonlocal cash, added, profit
        for end in sorted({e for e, _ in open_ if e <= until}):
            made = sum(p for e, p in open_ if e == end); open_[:] = [x for x in open_ if x[0] != end]; cash += made; profit += made
            if cash < o["start"]: added += o["start"]-cash; cash = o["start"]
    for i in sorted(range(len(bets)), key=lambda i: bets[i]["at"]):
        b = bets[i]; finish(b["at"]); scale[i] = cash*o["share"]*b.get("part", 1)/b["paid"] if b["paid"] else 0
        if b["end"] is not None: open_.append((b["end"], b["pnl"]*scale[i]))
    finish(float("inf")); return scale, dict(now=round(cash, 4), added=round(added, 4), profit=round(profit, 4), bet=round(cash*o["share"], 4))

def page(bots, o):
    """The accounts in Obsidian. The other pages keep the fixed size."""
    d = lambda v: f"{'-' if v < 0 else ''}${abs(v):,.2f}"
    PAGE.write_text("\n".join(["# Bot accounts", "", f"No real money. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", f"Each bot started with {d(o['start'])} and bets {100*o['share']:g}% of its account each time. When an account falls below {d(o['start'])}, it's topped back up. **Added** is what those top-ups came to. It isn't profit, so a bot can have {d(o['start'])} in its account and still be losing.", "",
        "| Bot | Account | Added | Profit | Finished bets |", "|---|---|---|---|---|"]+[f"| {b['name']} | {d(b['account']['now'])} | {d(b['account']['added'])} | {'+' if b['profit'] >= 0 else ''}{d(b['profit'])} | {b['finished']} |" for b in bots]+["",
        "Bets from before 30 Dec 2026 were worked out again the same way. The bots' own pages and the [[Scoreboard]] show the same bets at one fixed size, about $10 each, because that is what makes them fair to compare with past markets. The size and the start are `bot_accounts` in `config.yaml`.", ""]))

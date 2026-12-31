"""The dip bot: Sam's idea of 28 Dec. It makes the main bot's pick, waits for that side to get cheaper, and only then buys it, at the higher multiplier. Places no orders.

The pick uses the main rule in config.yaml, on the same Robinhood price. While it waits it judges BTC by the live price, not by Kalshi's line, which trails by up to a minute.
Every pick is kept, bought or not, so waiting can be compared with buying at once."""
import csv, datetime as dt, math, threading, time
from . import eager, feeds, ledger, real_money
from .strategy import ROOT, decide, fee, load_config, moves, needed, stopped
CSV, PAGE = ROOT/"data"/"dip_trades.csv", ROOT/"vault"/"Dip bot.md"
COLS = ["ticker","picked_at","rule","side","target","first_gap","first_left","first_contracts","first_cost","lowest","eager","need","entered","btc","gap","minutes_left","ahead","kalshi_behind","contracts","cost","multiplier","fee","result","settled_at","pnl","now_pnl"]
LAST = 1      # it never buys in the last minute, when Kalshi is already averaging the final price

def settings(cfg): return {**dict(enabled=False, min_drop_cents=5, still_ahead_moves=.5), **(cfg.get("dip_bot") or {})}

def rules(cfg):
    """The main bot's rules at this bot's own slider, without the late rule: at 99 cents there is hardly a multiplier to raise."""
    c = eager.rules(cfg, "dip"); c["late_rule"]["enabled"] = False; return c

def ahead(side, gap, move, left):
    """How far BTC is on the pick's side of the target, in normal moves. Below 0 means it's on the other side."""
    return moves(gap, move, left)*(1 if (gap > 0) == (side == "up") else -1)

def ready(o, pick, gap, move, left, cost):
    """The three checks before it buys: in time, cheap enough and the idea still stands."""
    return dict(time_ok=left >= LAST, drop_ok=bool(cost) and 0 < cost < 1 and 100*(float(pick["first_cost"])-cost) >= o["min_drop_cents"]-1e-6, ahead_ok=bool(move) and ahead(pick["side"], gap, move, left) >= o["still_ahead_moves"])

def behind(ticker, side):
    """How many dollars the exchanges' average has moved past Kalshi's own line, towards the pick. Only noted down, so Sam's idea about the slow line can be checked later."""
    from . import view
    m = view._live.get("market") or {}
    return round((m["average_all"][-1][1]-m["kalshi"][-1][1])*(1 if side == "up" else -1), 2) if m.get("ticker") == ticker and m.get("average_all") and m.get("kalshi") else ""

def look(cfg, mk, pick):
    """One look at the live market. Returns ("pick", a new row), ("buy", what to add to the row), ("wait", its cost now) or None."""
    from .paper import fill
    left = (mk["close_ts"]-time.time())/60; price, at = feeds.robinhood()
    if time.time()-at > cfg["safety"]["max_quote_age_seconds"]: return None
    b = feeds.book(mk["ticker"]); move = mk.get("move")
    if not b["up"] or not b["down"] or b["up"][0][0]+b["down"][0][0]-1 > cfg["safety"]["max_spread"]+1e-9: return None
    usd = cfg["money"]["dollars_per_trade"]; f = dict(up=fill(b["up"], usd), down=fill(b["down"], usd)); gap = price-cfg["price"]["robinhood_offset"]-mk["target"]; now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    if not pick:
        c = rules(cfg); side, rule, _ = decide(c, price, mk["target"], left, f["up"][1], f["down"][1], move)
        if not side: return None
        n, cost = f[side]; return "pick", {**dict.fromkeys(COLS, ""), **dict(ticker=mk["ticker"], picked_at=now, rule=rule, side=side, target=mk["target"], first_gap=round(gap, 2), first_left=round(left, 2), first_contracts=n, first_cost=round(cost, 4), lowest=round(cost, 4), eager=eager.name("dip"), need=round(needed(c["main_rule"], move, left), 2))}
    n, cost = f[pick["side"]]
    if not cost: return None
    if not all(ready(settings(cfg), pick, gap, move, left, cost).values()): return "wait", cost
    return "buy", dict(entered=now, btc=round(price, 2), gap=round(gap, 2), minutes_left=round(left, 2), ahead=round(ahead(pick["side"], gap, move, left), 2), kalshi_behind=behind(mk["ticker"], pick["side"]), contracts=n, cost=round(cost, 4), multiplier=round(1/cost, 3), fee=round(n*fee(cost), 4), lowest=round(min(cost, float(pick["lowest"])), 4))

def settle(rows):
    changed = False
    for r in rows:
        if r["result"]: continue
        res, val = feeds.result(r["ticker"])
        if res not in ("yes", "no"): continue
        won = (res == "yes") == (r["side"] == "up"); n, c = float(r["first_contracts"]), float(r["first_cost"]); changed = True
        if r["entered"]: ledger.settle(r, res); print(f"  DIP BOT {r['ticker']} {r['result']} ${r['pnl']:+.2f}", flush=True)
        else: r.update(result="won" if won else "lost", pnl=0)
        r.update(settled_at=val, now_pnl=round(n*(won-c-fee(c)), 2))
    if changed: save(rows)

def write(rows):
    tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV)

def save(rows): write(rows); page(rows)

def page(rows):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; total = lambda x, k: sum(float(r[k] or 0) for r in x); o = settings(load_config()); done = [r for r in rows if r["result"]]; got = [r for r in done if r["entered"]]; missed = [r for r in done if not r["entered"]]
    won = lambda x: f"{sum(r['result'] == 'won' for r in x)/len(x):.0%}" if x else ""; mult = lambda x, k: f"{sum(1/float(r[k]) for r in x)/len(x):.2f}x" if x else ""
    out = ["# Dip bot", "", f"Pretend money, separate from the [[Scoreboard]]. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "",
           f"It makes the main bot's pick, waits until that side is at least {o['min_drop_cents']:g}¢ cheaper, and buys it if BTC is still on the pick's side of the target by at least {o['still_ahead_moves']:g} normal moves. If the dip never comes, it doesn't bet.", "",
           "| | Bets | Won | Average multiplier | Profit |", "|---|---|---|---|---|",
           f"| Waited for the dip | {len(got)} | {won(got)} | {mult(got, 'cost')} | {cash(total(got, 'pnl'))} |", f"| Bought every pick at once instead | {len(done)} | {won(done)} | {mult(done, 'first_cost')} | {cash(total(done, 'now_pnl'))} |", "",
           f"Picks that never got cheap enough: {len(missed)}{f', and {won(missed)} of them won' if missed else ''}.", "", "Don't read much into this before a few hundred picks. Section 16 of [[Findings]] has the test on past markets.",
           *eager.table(got), "", "## Latest picks", "", "| Time | Side | Price at the pick | Lowest while it waited | Bought at | Result | Profit |", "|---|---|---|---|---|---|---|"]
    for r in rows[::-1][:40]: out.append(f"| {r['picked_at'][5:16].replace('T', ' ')} | {r['side']} | {100*float(r['first_cost']):.1f}¢ | {100*float(r['lowest']):.1f}¢ | {f'''{100*float(r['cost']):.1f}¢''' if r['entered'] else 'no bet'} | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] and r['entered'] else ''} |")
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def run(stop=None):
    from .paper import blocked
    rows, mk, last = ledger.read(CSV), None, 0; page(rows)
    while not (stop and stop.is_set()):
        try:
            if time.time()-last > 30: settle(rows); last = time.time()
            if mk is None or time.time() >= mk["close_ts"]: mk = None; mk = feeds.open_market()
            cfg = load_config(); left = (mk["close_ts"]-time.time())/60 if mk else 0; pick = next((r for r in rows if mk and r["ticker"] == mk["ticker"]), None); a = cfg["main_rule"]
            if mk and settings(cfg)["enabled"] and not stopped() and (LAST <= left and not pick["entered"] if pick else a["min_minutes_left"] <= left <= a["max_minutes_left"]):
                if time.time()-mk.get("move_at", 0) > 60: mk["move"] = feeds.usual_move(); mk["move_at"] = time.time()
                said = look(cfg, mk, pick)
                if said and said[0] == "pick": rows.append(said[1]); save(rows); print(f"  DIP BOT picks {said[1]['side']} at {said[1]['first_cost']} and waits for a dip", flush=True)
                elif said and said[0] == "wait" and said[1] < float(pick["lowest"]): pick["lowest"] = round(said[1], 4); write(rows)
                elif said and said[0] == "buy" and not blocked(cfg, [r for r in rows if r["entered"]], dt.date.today()):
                    pick.update(said[1]); save(rows); real_money.follow("dip", pick); print(f"  DIP BOT buys {pick['side']} x{pick['contracts']} at {pick['cost']}, first seen at {pick['first_cost']}", flush=True)
        except Exception as e: print(f"  dip bot: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(3)

def start(): threading.Thread(target=run, daemon=True).start()

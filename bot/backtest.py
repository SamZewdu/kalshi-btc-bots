"""Replay the past through your current settings."""
import sys, numpy as np, pandas as pd
from .strategy import ROOT, load_config, decide, fee
sys.path.insert(0, str(ROOT/"study")); from common import load, boot, BEST

def trades(cfg, d):
    out, seen = [], set()
    for r in d.sort_values("ts").itertuples():
        if r.ticker in seen or round(r.ask - r.bid, 4) > cfg["safety"]["max_spread"]: continue
        side, rule, _ = decide(cfg, r.px + cfg["price"]["robinhood_offset"], r.floor_strike, r.left, r.ask, 1 - r.bid, r.vol)
        if side:
            seen.add(r.ticker); c = r.ask if side == "up" else 1 - r.bid; win = (side == "up") == r.yes
            out.append(dict(day=r.day, rule=rule, win=win, cost=c, pnl=win - c - fee(c)))
    return pd.DataFrame(out, columns=["day","rule","win","cost","pnl"])

def run():
    cfg = load_config(); d = load(folder=BEST); days = sorted(d.day.unique()); half = days[len(days)//2]
    x = trades(cfg, d); stake = cfg["money"]["dollars_per_trade"]
    print(f"\n{d.ticker.nunique()} markets, {days[0]} to {days[-1]}. After fees. One trade per market, ${stake} each.")
    print("Uses Coinbase prices, because Robinhood keeps only a day of minute-by-minute history.")
    print("It ignores your daily limits. Treat a result as luck unless the likely range stays above zero.\n")
    print(f"{'':22}{'trades':>7}{'won':>8}{'needed':>8}{'cents/contract':>16}{'likely range':>18}{'profit':>10}")
    for name, y in (("Both rules", x), ("  main rule", x[x.rule=="main"]), ("  late rule", x[x.rule=="late"]),
                    ("Older half", x[x.day < half]), ("Newer half", x[x.day >= half]), ("Last 30 days", x[x.day.isin(days[-30:])])):
        if len(y) < 2: print(f"{name:22}{len(y):>7}"); continue
        lo, hi = boot(y); prof = (stake / y.cost * y.pnl).sum()
        print(f"{name:22}{len(y):>7}{y.win.mean():>8.1%}{(y.cost+fee(y.cost)).mean():>8.1%}{100*y.pnl.mean():>+16.2f}{f'{100*lo:+.1f} to {100*hi:+.1f}':>18}{prof:>+10.2f}")
    for name in ("main", "late"):
        y = x[x.rule == name]
        if len(y) and y.win.all():
            print(f"\nThe {name} rule never lost in {len(y)} trades, so its range is too kind. Losses could really run as high as "
                  f"{1 - .05 ** (1/len(y)):.1%}, and it breaks even at {1 - (y.cost + fee(y.cost)).mean():.1%}.")
    print("\nTo see this as charts: uv run python -m bot chart")
    return x

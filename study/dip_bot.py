"""Sam's idea of 28 Dec: keep the main bot's pick, wait for its price to drop, then buy it at the higher multiplier. Every past market here has been used before, so this is a check, not proof.
   uv run python study/dip_bot.py"""
import sys, numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore"); sys.path[:0] = [".", "study"]
from common import load, boot, BEST, fee
def line(n, y, days):
    if len(y) < 30: print(f"  {n:58s} n={len(y)}"); return
    lo, hi = boot(y); usd = (10/y.cost*y.pnl).sum()/days
    print(f"  {n:58s} n={len(y):5d} ({len(y)/days:4.1f}/day) won {y.win.mean():5.1%} needed {(y.cost+fee(y.cost)).mean():5.1%} mult {(1/y.cost).mean():.2f}x  {100*y.pnl.mean():+.2f}c ({100*lo:+.1f} to {100*hi:+.1f})  ${usd:+.2f}/day")
def table():
    d = load(folder=BEST); d = d[(d.ask-d.bid).round(4) <= .03].sort_values(["ticker", "ts"]); d["z"] = d.gap/(d.vol*np.sqrt(d.left)); return d
def picks(d, share):
    """The main bot's first signal in each market: the same rules as config.yaml, with the gap scaled by eagerness."""
    main = d.left.between(8, 11)&(d.mult > 1.2)&(d.z >= share); late = d.left.between(1, 5)&(d.mult <= 1.2)&(d.gap >= 300*share)&(d.z >= share)
    x = d[main|late].drop_duplicates("ticker")[["ticker", "ts", "up", "cost", "z", "left", "win", "pnl", "day"]].copy(); x["rule"] = np.where(x.left >= 8, "main", "late"); return x
def later(d, p):
    """Every later minute of those markets, priced on the pick's own side."""
    x = d[["ticker", "ts", "left", "bid", "ask", "yes", "day", "delta", "vol", "px"]].merge(p[["ticker", "ts", "up", "cost", "z", "rule"]].rename(columns=dict(ts="t0", cost="c0", z="z0")), on="ticker"); x = x[x.ts > x.t0].copy()
    x["cost"] = np.where(x.up, x.ask, 1-x.bid); x["win"] = x.up == x.yes; x["pnl"] = x.win-x.cost-fee(x.cost); x["my"] = np.where(x.up, x.delta, -x.delta)/(x.vol*np.sqrt(x.left)); x["drop"] = x.c0-x.cost; return x
if __name__ == "__main__":
    d = table(); days = d.day.nunique(); print(d.ticker.nunique(), "markets", d.day.min(), d.day.max(), days, "days"); first = lambda x: x.drop_duplicates("ticker")
    half = sorted(d.day.unique())[days//2]
    for share in (1, .5):
        p = picks(d, share); x = later(d, p); print(f"\nEAGERNESS {share:.0%} OF THE GAP"); line("main bot: buy at once, both rules", p, days); m = p[p.rule == "main"]; line("  main rule only", m, days); line("  late rule only", p[p.rule == "late"], days)
        x = x[(x.cost > 0)&(x.cost < 1)]; M, L = x[x.rule == "main"], x[x.rule == "late"]
        for drop in (.03, .05, .08, .10, .15, .20):
            y = first(M[M["drop"] >= drop-1e-9]); line(f"main pick, {100*drop:.0f}c cheaper, whatever BTC does", y, days)
            y = first(M[(M["drop"] >= drop-1e-9)&(M.my > 0)]); line(f"   and BTC still on its side of the target", y, days)
            for q in (.25, .5):
                y = first(M[(M["drop"] >= drop-1e-9)&(M.my >= q)]); line(f"   and still {q} normal moves ahead", y, days)
        for a, b in ((0, half), (half, "9")):
            pass
        for drop in (.05, .10): line(f"late pick, {100*drop:.0f}c cheaper, BTC still on its side", first(L[(L["drop"] >= drop-1e-9)&(L.my > 0)]), days)
        y = first(M[(M["drop"] >= .05-1e-9)&(M.my > 0)]); q = m[m.ticker.isin(y.ticker)]; line("same markets as '5c, still on side', bought at once instead", q, days); line("the markets that never gave that dip, bought at once", m[~m.ticker.isin(y.ticker)], days)
        line("   5c dip, older half", y[y.day < half], days/2); line("   5c dip, newer half", y[y.day >= half], days/2); line("   5c dip, only above 30c", y[y.cost > .3], days)
    print("\nEXCHANGES MOVED, KALSHI'S LINE STILL CATCHING UP (its line is the past minute's average, so half the last minute's move is still to come)")
    d["lag"] = np.nan; c = pd.read_parquet(BEST/"coinbase.parquet").set_index("ts").coinbase; prev = d.ts.sub(60).map(c); d["lag"] = (d.px-(d.px+prev)/2)/d.vol      # in normal one-minute moves
    for q in (.5, 1, 1.5):
        for nm, k in (("buy the way the exchanges moved", 1), ("buy the other way", -1)):
            y = d[(d.lag.abs() >= q)&d.left.between(2, 13)].copy(); y["up"] = np.sign(y.lag)*k > 0; y["cost"] = np.where(y.up, y.ask, 1-y.bid); y["win"] = y.up == y.yes; y["pnl"] = y.win-y.cost-fee(y.cost); y = first(y[(y.cost > .3)&(y.cost < .834)]); line(f"line {q} moves behind, {nm}", y, days)
    p = picks(d, 1); x = later(d, p[p.rule == "main"]).merge(d[["ticker", "ts", "lag"]], on=["ticker", "ts"]); x["with"] = np.where(x.up, x.lag, -x.lag); x = x[(x.cost > 0)&(x.cost < 1)&(x["drop"] >= .05-1e-9)&(x.my > 0)]
    line("5c dip and exchanges turning back our way (line behind)", first(x[x["with"] > .25]), days); line("5c dip and exchanges still moving against us", first(x[x["with"] < -.25]), days)

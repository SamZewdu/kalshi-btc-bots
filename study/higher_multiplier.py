"""Sam's question of 28 Dec: the Main bot's main rule, but only at a higher multiplier. Levels fixed before looking: 1.2x (today), 1.3x, 1.4x, 1.6x, 2x. All these markets have been used before, so this is a check, not proof.
Run: uv run --no-sync --with scikit-learn python study/higher_multiplier.py"""
import sys, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
from evolve import D, BASE, STAKE, table, grid, entries, fee
from hold_up import boot, falls
T = {k: grid(table(D/k)) for k in ("oldest", "older", "long")}
def bets(k, **change):
    tick, G = T[k]; j, s, c = entries({**BASE, **change}, G); ok = j >= 0; win = (s[ok] > 0) == tick.yes.values[ok]; c = c[ok]
    return tick[ok].assign(cost=c, won=win, cents=100*(win-c-fee(c)), usd=STAKE/c*(win-c-fee(c)), part=k)
def show(name, b, days):
    if len(b) < 15: print(f"{name:30} {len(b)} bets, won {b.won.sum()}, ${b.usd.sum():+.0f}"); return
    (lo, hi), _ = boot(b); print(f"{name:30} {len(b):5} bets {len(b)/days:5.2f}/day won {b.won.mean():.1%} needed {(b.cost+fee(b.cost)).mean():.1%} avg {(1/b.cost).mean():.2f}x {b.cents.mean():+.2f}c ({lo:+.1f} to {hi:+.1f}) ${b.usd.sum():+.0f} ${b.usd.sum()/days:+.2f}/day worst fall ${falls(b)[0]:.0f}")
N = {k: (t.close_ts.max()-t.close_ts.min())/86400 for k, (t, _) in T.items()}; print({k: (len(t), round(N[k]), t.day.min(), t.day.max()) for k, (t, _) in T.items()})
for z, parts in ((1, ("oldest", "older", "long")), (.5, ("older", "long"))):      # the oldest months only have markets with a big gap
    print(f"\nGAP OF AT LEAST {z} NORMAL MOVES, {' + '.join(parts)}"); days = sum(N[k] for k in parts); every = None
    for m in (1.2, 1.3, 1.4, 1.6, 2):
        b = pd.concat([bets(k, zmin=z, cmax=.833 if m == 1.2 else round(1/m-1e-4, 4)) for k in parts]).sort_values("close_ts"); every = b if every is None else every; show(f"above {m}x", b, days)
        if z == 1:
            for k in parts: show(f"    {k}", b[b.part == k], N[k])
    print("  the same first bets as today, split by multiplier"); x = 1/every.cost
    for a, c in ((1.2, 1.3), (1.3, 1.4), (1.4, 1.6), (1.6, 2), (2, 9)): show(f"  {a}x to {c}x", every[(x > a) & (x <= c)], days)

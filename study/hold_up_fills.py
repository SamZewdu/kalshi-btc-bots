"""How much worse can the Solo bot's real prices be before the edge is gone? A check on study/hold_up.py, not a search: the rule stays the same. Run: uv run --with scikit-learn python study/hold_up_fills.py"""
import sys, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
from hold_up import D, STAKE, fee, boot, bets
B = {k: bets(k) for k in ("oldest", "older", "long")}; un = set(pd.read_parquet(D/"long"/"search"/"untouched.parquet").ticker); B["long"] = B["long"][B["long"].ticker.isin(un)]
fair = pd.concat(B.values()).sort_values("close_ts")
def show(name, b): (lo, hi), p = boot(b); print(f"{name:36} {len(b)} bets {b.cents.mean():+.2f}c ({lo:+.1f} to {hi:+.1f})")
show("at the price on screen", fair)
for w in (.005, .01, .02): c = fair.cost+w; show(f"paying {100*w:g}c more each time", fair.assign(cents=100*(fair.won-c-fee(c))))
rows = []
for k, b in B.items():      # one minute late: the same side, at the price one minute after the signal
    q = pd.read_parquet(D/k/"quotes.parquet")[["ticker", "ts", "bid", "ask"]]; m = pd.read_parquet(D/k/"markets.parquet").set_index("ticker").result
    x = b.assign(up=(b.ticker.map(m) == "yes") == b.won, ts=b.close_ts-60*b.left+60).merge(q, on=["ticker", "ts"], how="left"); x["c1"] = np.where(x.up, x.ask, 1-x.bid); rows.append(x)
x = pd.concat(rows).dropna(subset=["c1"]); x = x[(x.c1 > 0) & (x.c1 < 1)]; show("one full minute late, any price", x.assign(cents=100*(x.won-x.c1-fee(x.c1)))); print("price moves in that minute: average", round(100*(x.c1-x.cost).mean(), 2), "c, usual size", round(100*(x.c1-x.cost).std(), 1), "c")

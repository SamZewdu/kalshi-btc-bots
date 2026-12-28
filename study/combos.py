"""Whole configs side by side: recent (picked on), older (not picked on), all. Uses the bot's own decide()."""
import sys, copy, pandas as pd, numpy as np
from common import load, boot, BEST, D; sys.path.insert(0, str(D.parent)); from bot.strategy import load_config; from bot.backtest import trades
d = load(folder=BEST); c0 = load_config(); c0["money"]["dollars_per_trade"] = 10; R = []
for name, m, l in (("$10 / $10", (10,0), (10,0)), ("$90 / $90", (90,0), (90,0)), ("$150 / $300", (150,0), (300,0)), ("1 normal move / $300", (0,1), (300,0)), ("1 normal move / 3 normal moves", (0,1), (0,3)),
                   ("main only, 1 normal move", (0,1), None), ("late only, $300", None, (300,0)), ("late only, 3 normal moves", None, (0,3))):
    c = copy.deepcopy(c0)
    for k, v in (("main_rule", m), ("late_rule", l)): c[k].update(enabled=v is not None); c[k].update(dict(zip(("min_gap_dollars","min_gap_moves"), v or (0,0))))
    x = trades(c, d); r = dict(config=name)
    for p, y in (("older", x[x.day < "2026-11-05"]), ("recent", x[x.day >= "2026-11-05"]), ("all", x)): lo, hi = boot(y); r.update({p+"_n": len(y), p+"_c": round(100*y.pnl.mean(),2), p+"_range": f"{100*lo:+.1f} to {100*hi:+.1f}", p+"_usd": round((10/y.cost*y.pnl).sum())})
    R.append(r)
pd.set_option("display.width",250); pd.set_option("display.max_columns",30); print(pd.DataFrame(R).to_string(index=False))

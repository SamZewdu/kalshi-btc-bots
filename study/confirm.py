"""Rules picked on 5 Nov to 27 Dec, written down BEFORE looking at 30 Jun to 4 Nov, then scored once on those older months.
Written 26 Dec 2026, 9:24 PM MST. Don't add rules here after seeing the result."""
import numpy as np, pandas as pd, json
from improve import load, first, stat, maker, D
SEEN = "2026-11-05"
main = lambda x: x.left.between(8,11) & (x.mult > 1.2)
late = lambda x: x.left.between(1,5) & (x.mult <= 1.2)
RULES = [
 ("Main, gap $90 or more",               lambda x: first(x[main(x) & (x.gap >= 90)])),
 ("Main, gap $150 or more",              lambda x: first(x[main(x) & (x.gap >= 150)])),
 ("Main, gap at least 1 normal move",    lambda x: first(x[main(x) & (x.z.abs() >= 1)])),
 ("Main, gap at least 1.25 normal moves",lambda x: first(x[main(x) & (x.z.abs() >= 1.25)])),
 ("Late, gap $90 or more",               lambda x: first(x[late(x) & (x.gap >= 90)])),
 ("Late, gap $300 or more",              lambda x: first(x[late(x) & (x.gap >= 300)])),
 ("Late, gap at least 3 normal moves",   lambda x: first(x[late(x) & (x.z.abs() >= 3)])),
]
if __name__ == "__main__":
    pd.set_option("display.width",220); pd.set_option("display.max_columns",30)
    d = load(); new, seen = d[d.day < SEEN], d[d.day >= SEEN]; R = []
    print(f"older months: {new.ticker.nunique()} markets, {new.day.min()} to {new.day.max()}; picked on: {seen.ticker.nunique()} markets")
    for name, f in RULES:
        for how in ("buy now", "limit, strict", "limit, touch"):
            r = dict(rule=name, how=how)
            for part, x in (("older", new), ("picked_on", seen), ("all", d)):
                s = f(x)
                if how != "buy now": s = maker(s[s.left >= 2].assign(side_up=lambda y: y.up), how == "limit, strict")
                r.update({f"{part}_{k}": v for k, v in stat(s).items() if k in ("n","won","c","lo","hi","usd10")})
            R.append(r)
    t = pd.DataFrame(R); t.to_csv(D/"confirm.csv", index=False)
    for p in ("older","picked_on","all"): print("\n" + p); print(t[["rule","how"] + [c for c in t if c.startswith(p)]].to_string())

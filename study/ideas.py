"""Write data/ideas.json for the chart page: each idea scored only on 30 Jun to 4 Nov, which none of them was picked from."""
import json, pandas as pd
from confirm import RULES, SEEN, load, maker, stat, first, main, late, D
d = load(); x = d[d.day < SEEN]; R = dict(RULES); rows = []
def add(name, y): s = stat(y); rows.append(dict(name=name, n=s["n"], won=s["won"]/100, need=None, avg=s["c"], lo=s["lo"], hi=s["hi"]))
lim = lambda f, strict: maker((lambda s: s[s.left >= 2].assign(side_up=lambda y: y.up))(f(x)), strict)
M1, L3 = R["Main, gap at least 1 normal move"], R["Late, gap $300 or more"]
add("Main: gap $10 or more", first(x[main(x) & (x.gap >= 10)]))
for k, n in (("Main, gap $90 or more","Main: gap $90 or more"),("Main, gap $150 or more","Main: gap $150 or more"),("Main, gap at least 1 normal move","Main: gap of 1 normal move")): add(n, R[k](x))
add("Main: 1 move, limit order, worst case", lim(M1, True)); add("Main: 1 move, limit order, best case", lim(M1, False))
add("Late: gap $10 or more", first(x[late(x) & (x.gap >= 10)]))
for k, n in (("Late, gap $90 or more","Late: gap $90 or more"),("Late, gap $300 or more","Late: gap $300 or more"),("Late, gap at least 3 normal moves","Late: gap of 3 normal moves")): add(n, R[k](x))
add("Both: 1 normal move, then $300 late", first(x[(main(x) & (x.z.abs() >= 1)) | (late(x) & (x.gap >= 300))]))
(D/"ideas.json").write_text(json.dumps(dict(rows=rows, note=f"Scored only on {x.ticker.nunique():,} markets from Jun 30 to Nov 4. The ideas were picked from later months, so this is a fair check. Blue would mean the whole likely range is above zero. These don't change with the sliders.")))
print(pd.DataFrame(rows).drop(columns="need").to_string())

"""Adds up the month-by-month check of the settings search: each month is scored by rules picked on earlier months only."""
import json, sys, numpy as np; sys.path[:0] = ["study"]; from common import D
for w in sys.argv[1:] or ("walk", "steady"):
    R = json.loads((D/"evolve"/f"{w}.json").read_text()); print("\n"+w)
    tot = {}
    for r in R:
        A = dict(winner=r["test"][0], top10=None, committee=r["committee"], main=r["base_test"]); A["top10"] = {k: np.mean([t.get(k, 0) for t in r["test"]]) for k in ("n", "cents", "usd_day")}
        for k, v in A.items(): tot.setdefault(k, []).append((v["n"], v.get("cents", 0), v.get("usd_day", 0), r["month"]))
        print(r["month"], r["seed"], " ".join(f"{k} {v.get('cents', 0):+.2f}c ${v.get('usd_day', 0):+.2f}/day n={v['n']:.0f} |" for k, v in A.items()))
    for k, v in tot.items(): a = np.array([x[:3] for x in v], float); print(f"  {k:10} {np.average(a[:,1], weights=a[:,0]):+.2f}c a contract, ${a[:,2].mean():+.2f} a day, months above zero {np.mean(a[:,1] > 0):.0%}")

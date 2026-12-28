"""The final exam: rules locked at 3:45 AM on 28 Dec 2026, before any April to June result was looked at, then scored once on those markets.
Don't add or change rules here after seeing the result, and don't use data/older/ to pick anything. It is spent after this.
   uv run --with scikit-learn python study/exam.py"""
import sys, json, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
from evolve import D, BASE, OPT, table, grid, report, words
TUNED = {**BASE, "cmin": .5, "cmax": .98, "zmin": 1, "r1max": 0, "r15min": 0, "r60max": 1}
FINALISTS = {"Main rule, Normal": BASE,                    # today's best bot, to compare with
    "Tuned main (round 3)": TUNED,                         # the candidate
    "Wide-search winner (round 1)": {**BASE, "cmin": .75, "cmax": .98, "zmin": 1, "r1max": 0, "r5min": .5, "r15min": 0, "r60max": 1, "wild": .85},
    "Main rule, Very eager (not a candidate)": {**BASE, "zmin": .5}}      # how Sam's slider is set now
if __name__ == "__main__":
    out = D/"evolve"/"exam.json"
    if out.exists(): sys.exit(f"Already done. Results are in {out}")
    d = table(D/"older"); tick, G = grid(d); yes = np.repeat(tick.yes.values[:, None], 14, 1); every = np.ones(len(tick), bool); mon = tick.day.str[:7].values; print(len(tick), "markets", tick.day.min(), tick.day.max()); R = {}
    for k, g in FINALISTS.items():
        R[k] = dict(rule=g, all=report(g, G, None, yes, tick, every), months={m: report(g, G, None, yes, tick, mon == m) for m in np.unique(mon)}); print("\n"+k, "|", words(g)); print("  ", {a: float(b) for a, b in R[k]["all"].items()}); [print("    ", m, {a: float(v[a]) for a in ("n", "won", "need", "cents", "usd_day")}) for m, v in R[k]["months"].items()]
    out.write_text(json.dumps(dict(markets=len(tick), results=R), default=float, indent=1))

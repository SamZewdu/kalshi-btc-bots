"""How close would a line drawn ahead of Kalshi's price get to where it really ended? Compares ways to draw it, on the markets recorded so far.

    uv run python study/heading_line.py"""
import csv, glob, gzip, json, math, sys, numpy as np
from pathlib import Path
from statistics import NormalDist
ROOT = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
from bot import ai
N = NormalDist(); M = {}
for f in glob.glob(str(ROOT/"data"/"prices"/"*.json.gz")):
    m = json.load(gzip.open(f)); k = m.get("kalshi") or []
    if k and m["close"]-k[-1][0] < 6: M[m["ticker"]] = m
at = lambda L, t: next((p for s, p in reversed(L) if s <= t), None); R = []
import datetime as dt
for r in csv.DictReader(open(ROOT/"data"/"ai_log.csv")):
    m = M.get(r["ticker"])
    if not m: continue
    left = float(r["minutes_left"]); t = dt.datetime.fromisoformat(r["at"]).timestamp(); end = m["kalshi"][-1][1]; k = at(m["kalshi"], t); k5 = at(m["kalshi"], t-300) or m["kalshi"][0][1]
    if k is None or left < 1: continue
    z = float(r["zz"]); btc = float(r["btc"]); gap = btc-float(r["target"])
    if abs(z) < .02 or abs(z) >= 6: continue
    sd = gap/z; p = min(.995, max(.005, float(r["chance"]))); span = max(60, min(300, t-m["kalshi"][0][0]))
    R.append((r["ticker"], left, sd, end, k, btc, float(r["target"])+sd*N.inv_cdf(p), k+(k-k5)/span*60*left))
T = [r[0] for r in R]; A = np.array([r[1:] for r in R]); left, sd, end = A[:, 0], A[:, 1], A[:, 2]
print(len(R), "looks in", len(set(T)), "markets. Average miss in dollars, and how often it pointed the right way from Kalshi's line")
for lo, hi in ((1, 15), (10, 15), (5, 10), (1, 5)):
    w = (left >= lo) & (left < hi); print(f"{lo}-{hi} min left, {w.sum()} looks:", "  ".join(f"{n} ${np.abs(A[w, i]-end[w]).mean():.1f}"+(f" ({100*np.mean(np.sign(A[w, i]-A[w, 3]) == np.sign(end[w]-A[w, 3])):.0f}%)" if i != 3 else "") for n, i in (("stays flat", 3), ("price now", 4), ("AI's end", 5), ("trend carried on", 6))), f"| AI's side of flat, in range: 50% {100*np.mean(np.abs(end[w]-A[w, 5]) < .674*sd[w]):.0f}%, 80% {100*np.mean(np.abs(end[w]-A[w, 5]) < 1.282*sd[w]):.0f}%")

g = np.array([r[6] for r in R])-A[:, 4]
print("\nThe AI's end, kept within so many normal moves of the price now:")
for cap in (0, .1, .25, .5, 9):
    e = A[:, 4]+np.clip(g, -cap*sd, cap*sd); print(f"  {cap}: miss ${np.abs(e-end).mean():.1f}, 50% range {100*np.mean(np.abs(end-e) < .674*sd):.0f}%, 80% range {100*np.mean(np.abs(end-e) < 1.282*sd):.0f}%, on the AI's side of the target {100*np.mean((e > A[:, 4]-g*0-(A[:, 4]-np.array([M[t]['target'] for t in T]))) == (A[:, 5] > np.array([M[t]['target'] for t in T]))):.0f}%")

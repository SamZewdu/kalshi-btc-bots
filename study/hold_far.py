"""Sam asked on 1 Jan 2027: don't sell when crossing back is unlikely, and check more often if it helps. Main's selling rule (on course to cross within a minute) next to versions that hold while Bitcoin is far ahead.
"Far" is the gap in normal moves for the time left. Past year, one look a minute, second fee paid. Rules fixed before looking. These markets have all been used before.
Run: uv run --no-sync python study/hold_far.py"""
import contextlib, io, sys, numpy as np; sys.path[:0] = [".", "study"]
with contextlib.redirect_stdout(io.StringIO()): import best_sale as X
Q, B, fee = X.Q, X.B, X.fee; z, left = Q.lead.values, Q.left.values; soon = X.rule(*X.NOW); ch = Q.chance.values; beat = Q.sell.values-fee(Q.sell.values) > ch
W = {"hold": np.zeros(len(Q), bool), "today": soon}
for k in (.1, .25, .5, .75, 1, 1.5): W[f"today, but hold while {k} moves ahead"] = soon & (z < k)
for k in (0, .1, .25, .5, .75): W[f"only: under {k} moves ahead"] = z < k
W["today, and the offer beats its chance"] = soon & beat; W["offer beats its chance by 2c"] = Q.sell.values-fee(Q.sell.values) > ch+.02
for k in (1, 1.5): W[f"today under {k} moves, and a buyer pays under 90c"] = soon & (z < k) & (Q.sell.values < .9)
early = (B.rule == "early").values
for name, m in (("Main's 1.2x rule", early), ("Main's old late rule", ~early)):
    print(f"\n{name}: {m.sum()} bets")
    for n, ok in W.items():
        for late in (False, True):
            if late and n == "hold": continue
            r, k = X.result(ok, late); X.say(("  a minute later: " if late else "")+n, r, k, m) if m[k].any() or n == "hold" else print(n, "never sold")
        if n not in ("today", "hold"): a, b = X.lead_over(np.where(m, X.result(ok)[0], 0), np.where(m, X.result(soon)[0], 0)); print(f"      against today's, likely range {a:+.3f} to {b:+.3f}")
print("\ntoday's sales by how far ahead Bitcoin was: sold, price after fee, would have won, gained or lost by selling per contract (likely range)")
s = Q[soon & (Q.sell >= .01)].drop_duplicates("ticker").copy(); s["won"] = s.ticker.map(B.win).astype(float); s["rule"] = s.ticker.map(B.rule); s["day"] = s.ticker.map(B.day); s["add"] = s.sell-fee(s.sell)-s.won; X.S.R = np.random.default_rng(0)
for a, b in ((-99, 0), (0, .1), (.1, .25), (.25, .5), (.5, .75), (.75, 1), (1, 1.5), (1.5, 99)):
    for r in ("early", "late"):
        v = s[(s.lead >= a) & (s.lead < b) & (s.rule == r)]
        if len(v) > 4: lo, hi = X.S.rng(v["add"], v.day); print(f"  {r:5} {a:>5} to {b:<4}: {len(v):3}  {100*(v.sell-fee(v.sell)).mean():.1f}c  {v.won.mean():.1%}  {100*v['add'].mean():+.1f}c ({lo:+.1f} to {hi:+.1f})")

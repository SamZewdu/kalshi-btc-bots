"""Sam asked on 29 Dec: after the Main bot sells early, is it worth buying again if the picture changes? Follows study/stop_loss.py: the same past bets, sold when BTC is on course to cross the target within a minute.
After the sale it looks once a minute. The first look that fits buys $10 at the price really on offer, with the fee, and holds to the end or sells by the same rule. The ways were fixed before looking. These markets have all been used before.
Run: uv run --no-sync python study/buy_back.py"""
import contextlib, io, sys, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
with contextlib.redirect_stdout(io.StringIO()): import stop_loss as T
S, fee, KEYS = T.S, T.fee, T.S.KEYS; SOON = "BTC on course to cross within a minute"
def table(k_pick):
    P = [S.one(k, k_pick) for k in KEYS]; B = pd.concat([p[1] for p in P]).sort_values("close_ts").set_index("ticker"); Q = pd.concat([p[2] for p in P]).sort_values(["ticker", "ts"]).merge(S.d[["ticker", "ts", "p"]], on=["ticker", "ts"], how="left"); Q["chance"] = np.where(Q.up, Q.p, 1-Q.p); return B, Q
def run(title, B, Q):
    Q = Q.reset_index(drop=True); soon = T.ways(Q)[SOON] & (Q.sell >= .01); Q["soon"] = soon; first = Q[soon].drop_duplicates("ticker").set_index("ticker"); Q["win"] = Q.ticker.map(B.win); Q["day"] = Q.ticker.map(B.day); Q["part"] = Q.ticker.map(B.part)
    after = Q[Q.ts > Q.ticker.map(first.ts)].copy(); after["same"] = np.where(after.up, after.ask, 1-after.bid); after["other"] = np.where(after.up, 1-after.bid, after.ask); after["same_sell"], after["other_sell"] = after.sell, 1-after.same
    hold = 10/B.cost*(B.win-B.cost-fee(B.cost)); s = first.sell.reindex(B.index); out = hold.where(s.isna(), 10/B.cost*(s-B.cost-fee(B.cost)-fee(s))); ok = after.ask-after.bid <= .0301
    print(f"\n{title}: {len(B)} bets, {len(first)} sold, {after.ticker.nunique()} with a look after the sale\n{'hold to the end':62} ${hold.sum():+5.0f} worst fall ${S_fall(hold):4.0f}\n{'sell and stay out':62} ${out.sum():+5.0f} worst fall ${S_fall(out):4.0f}")
    e1, e2 = after.chance-after.same-fee(after.same), 1-after.chance-after.other-fee(after.other)
    W = {"same side, BTC back on its side and no longer heading across": (ok & (after.lead > 0) & ~after.soon, None), "same side, BTC half a normal move ahead again": (ok & (after.lead >= .5), None), "same side, BTC 1 normal move ahead again": (ok & (after.lead >= 1), None), "same side, 1 normal move ahead and under 83.3¢ (Main's rule)": (ok & (after.lead >= 1) & (after.same < 1/1.2), None),
         "other side, BTC crossed": (None, ok & (after.lead < 0)), "other side, BTC half a normal move across": (None, ok & (after.lead <= -.5)), "other side, BTC 1 normal move across": (None, ok & (after.lead <= -1)), "other side, 1 normal move across and under 83.3¢ (Main's rule)": (None, ok & (after.lead <= -1) & (after.other < 1/1.2)),
         "either side, half a normal move": (ok & (after.lead >= .5), ok & (after.lead <= -.5)), "either side, 1 normal move and under 83.3¢ (Main's rule)": (ok & (after.lead >= 1) & (after.same < 1/1.2), ok & (after.lead <= -1) & (after.other < 1/1.2)), "either side, its own chance beats the price by 2¢": (ok & (e1 >= .02), ok & (e2 >= .02) & ~(ok & (e1 >= .02)))}
    no = pd.Series(False, after.index)
    for late in (0, 1):
        if late: print("  bought one minute later than that")
        for n, (a, b) in W.items():
            a, b = no if a is None else a, no if b is None else b; x = after.assign(is_same=a)[a | b].drop_duplicates("ticker").copy(); x["cost"] = np.where(x.is_same, x.same, x.other)
            if late:
                nxt = after.groupby("ticker")[["same", "other"]].shift(-1).loc[x.index]; x["cost"] = np.where(x.is_same, nxt.same, nxt.other)
            x = x[(x.cost > .01) & (x.cost < .995)]
            if len(x) < 5: print(f"{n:62} only {len(x)} bought"); continue
            won = x.is_same == x.win; per = won-x.cost-fee(x.cost); u = 10/x.cost*per; add = u.set_axis(x.ticker.values).reindex(B.index).fillna(0); tot = out+add
            sgn = np.where(after.ticker.map(x.set_index("ticker").is_same).fillna(True).astype(bool), 1, -1); y = after[after.ts > after.ticker.map(x.set_index("ticker").ts)+60*late]; sg = pd.Series(sgn, after.index)[y.index]; hit = y[(y.lead_usd*sg+(y.speed*sg).fillna(0) < 0)].drop_duplicates("ticker").set_index("ticker"); sg = sg[hit.index] if False else pd.Series(sgn, after.index).groupby(after.ticker).first()
            sp = pd.Series(np.where(sg.reindex(hit.index) > 0, hit.same_sell, hit.other_sell), hit.index); X = x.set_index("ticker"); sp = sp[sp >= .01].reindex(X.index); u2 = pd.Series(np.where(sp.notna(), 10/X.cost*(sp-X.cost-fee(X.cost)-fee(sp)), 10/X.cost*((X.is_same == X.win)-X.cost-fee(X.cost))), X.index)
            lo, hi = S.rng(per, x.day); print(f"{n:62} ${tot.sum():+5.0f} worst fall ${S_fall(tot):4.0f} | {len(x):3} bought at {100*x.cost.mean():.1f}¢, won {won.mean():.0%}, {100*per.mean():+.1f}c ({lo:+.1f} to {hi:+.1f}), ${u.sum():+.0f} | "+" ".join(f"{k} ${u[x.part == k].sum():+.0f}" for k in KEYS)+f" | selling it by the same rule too: ${u2.sum():+.0f}")
def S_fall(u): t = u.cumsum().values; return (np.maximum.accumulate(np.r_[0, t])[1:]-t).max()
run("Main's early rule", *table(S.solo)); run("Main's late rule", *table(T.late))

"""Sam's question of 29 Dec: why not use a stop loss, or sell early when the price is moving the wrong way? The Solo bot's bets on every past market, sold early by rules fixed before looking.
It looks once a minute, sells at the price a buyer was really offering then, and pays Kalshi's fee again. All these markets have been used before, so a good number is a lead, not proof.
Run: uv run --no-sync python study/sell_early.py"""
import sys, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
import improve; from improve import feats, fit; from common import D, fee
STAKE, KEYS = 10, ("oldest", "older", "long")
def solo(d): return d.left.between(8, 11) & (d.z.abs() >= 1) & (d.cost < 1/1.2) & (d.spread <= .0301)
def one(k, pick=solo):
    improve.L = D/k; d = improve.load(); d["part"] = k
    b = d[pick(d)].sort_values("ts").drop_duplicates("ticker")
    q = pd.read_parquet(D/k/"quotes.parquet"); q = q[q.ticker.isin(set(b.ticker))].merge(b[["ticker", "close_ts", "floor_strike", "up", "cost"]].rename(columns={"cost": "paid"}).assign(t0=b.ts.values), on="ticker"); q = q[(q.ts > q.t0) & (q.ts < q.close_ts)].copy()
    c = pd.read_parquet(D/k/"coinbase.parquet").set_index("ts").coinbase; c = c.reindex(range(int(c.index.min()), int(c.index.max())+60, 60)).ffill(limit=2); lr = np.log(c).diff(); vol = lr.rolling(60, min_periods=30).std()
    s = np.where(q.up, 1, -1); px = q.ts.map(c); v = q.ts.map(vol)*px; q["left"] = (q.close_ts-q.ts)/60
    q["lead"] = s*(px-q.floor_strike)/(v*np.sqrt(q.left)); q["lead_usd"] = s*(px-q.floor_strike); q["last"] = s*q.ts.map(lr)*px/v
    q["sell"] = np.where(q.up, q.bid, 1-q.ask); q["low"] = np.where(q.up, q.bid_low, 1-q.ask_high)
    return d, b, q
L = {k: one(k) for k in KEYS}; d = pd.concat([L[k][0] for k in KEYS], ignore_index=True); B = pd.concat([L[k][1] for k in KEYS]).sort_values("close_ts").set_index("ticker"); Q = pd.concat([L[k][2] for k in KEYS]).sort_values(["ticker", "ts"])
# its own chance, learned on earlier months only
mo, x = d.day.str[:7], feats(d); y = d.yes.values.astype(float); d["p"] = np.nan
for m in sorted(mo.unique())[2:]: tr, te = (mo < m).values, (mo == m).values; d.loc[te, "p"] = 1/(1+np.exp(-x[te]@fit(x[tr], y[tr])))
Q = Q.merge(d[["ticker", "ts", "p"]], on=["ticker", "ts"], how="left"); Q["chance"] = np.where(Q.up, Q.p, 1-Q.p)
Q["later"] = Q.groupby("ticker").sell.shift(-1)
RULES = {"stop loss: 10¢ under what it paid": lambda q: q.sell <= q.paid-.10, "stop loss: 20¢ under": lambda q: q.sell <= q.paid-.20, "stop loss: 30¢ under": lambda q: q.sell <= q.paid-.30, "stop loss: half the price": lambda q: q.sell <= q.paid/2,
         "BTC's lead is under half a normal move": lambda q: q.lead < .5, "BTC crossed the target": lambda q: q.lead < 0, "BTC moved 1 normal move against it in a minute": lambda q: q["last"] <= -1, "BTC moved 2 normal moves against it in a minute": lambda q: q["last"] <= -2,
         "take the profit at 95¢": lambda q: q.sell >= .95, "sell when the offer beats its own chance": lambda q: q.sell-fee(q.sell) > q.chance}
hold = (B.win-B.cost-fee(B.cost)); R = np.random.default_rng(0)
def rng(v, day):      # likely range, resampling whole days
    g = pd.DataFrame(dict(v=v.values, d=day.values)).groupby("d").v.agg(["sum", "count"]).values; i = R.integers(0, len(g), (4000, len(g))); s = g[i].sum(1); return np.percentile(100*s[:, 0]/s[:, 1], [2.5, 97.5])
def fall(v): t = (STAKE/B.cost*v).cumsum().values; return (np.maximum.accumulate(np.r_[0, t])[1:]-t).max()
def show(name, v, sold=None):
    u = STAKE/B.cost*v; lo, hi = rng(v, B.day); out = f"{name:50} {100*v.mean():+.2f}c ({lo:+.1f} to {hi:+.1f}) ${u.sum():+6.0f} worst fall ${fall(v):4.0f} worst day ${u.groupby(B.day).sum().min():4.0f}"
    if sold is not None: a, b = rng(v-hold, B.day); out += f" | sold {len(sold):4}, {B.win[sold].mean():4.0%} would have won | against holding {100*(v-hold).mean():+.2f}c ({a:+.2f} to {b:+.2f}) | " + " ".join(f"{k} {100*(v-hold)[B.part == k].mean():+.2f}" for k in KEYS)
    print(out)
def sell(ok, col="sell"):
    h = Q[ok & (Q.sell >= .01)].drop_duplicates("ticker").set_index("ticker"); s = h[col].reindex(B.index); v = hold.copy(); k = s.notna(); v[k] = (s-B.cost-fee(B.cost)-fee(s))[k]; return v, B.index[k]
print(f"{len(B)} bets, {B.day.min()} to {B.day.max()}, won {B.win.mean():.1%}, {B.part.value_counts().to_dict()}"); show("hold to the end", hold); print("\nlooking once a minute")
for n, f in RULES.items(): show(n, *sell(f(Q)))
print("\nsold one minute later than that")
for n, f in RULES.items(): show(n, *sell(f(Q) & Q.later.notna(), "later"))
print("\nstop losses that sell at exactly the stop price the moment it is touched (the best case; a real one often gets less)")
for n, s in (("10¢ under", Q.paid-.10), ("20¢ under", Q.paid-.20), ("30¢ under", Q.paid-.30), ("half the price", Q.paid/2)): Q["at"] = s; show(n, *sell(Q.low <= s, "at"))
print("\nwhat a stop really sells at, against how often those bets went on to win")
for n in list(RULES)[:6]: h = Q[RULES[n](Q) & (Q.sell >= .01)].drop_duplicates("ticker"); print(f"{n:50} sold at {100*h.sell.mean():.1f}¢ on average, fee {100*fee(h.sell).mean():.1f}¢, won {100*B.win.reindex(h.ticker).mean():.1f}% if held")

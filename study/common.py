import pathlib, numpy as np, pandas as pd
D = pathlib.Path(__file__).parent.parent / "data"
BEST = D/"long" if all((D/"long"/f"{k}.parquet").exists() for k in ("markets","quotes","coinbase","bitstamp")) else D   # six months if downloaded, else one
def fee(p): return 0.07 * p * (1 - p)          # Kalshi standard taker fee per contract
def load(price=None, folder=D):
    """One row per market per minute-left (1..14). `price`: optional ts->price Series (default: Coinbase/Bitstamp mean)."""
    m = pd.read_parquet(folder/"markets.parquet"); m = m[m.result.isin(["yes","no"])]
    q = pd.read_parquet(folder/"quotes.parquet")
    c = pd.read_parquet(folder/"coinbase.parquet").set_index("ts").coinbase
    b = pd.read_parquet(folder/"bitstamp.parquet").set_index("ts").bitstamp
    px = pd.concat([c, b], axis=1).sort_index(); mid = px.mean(axis=1)
    if price is None: price = c
    d = q.merge(m[["ticker","close_ts","floor_strike","expiration_value","result"]], on="ticker")
    d = d.dropna(subset=["floor_strike"]); d["left"] = (d.close_ts - d.ts) / 60
    d = d[(d.left >= 1) & (d.left <= 14)].copy(); d["left"] = d.left.astype(int)
    d["px"] = d.ts.map(price); d["settle"] = pd.to_numeric(d.expiration_value.astype(str).str.replace(",", ""), errors="coerce")      # some older values have commas or are blank
    r = np.log(c).diff(); vol = r.rolling(60, min_periods=30).std()      # past hour, per sqrt(minute)
    d["vol"] = d.ts.map(vol) * d.px
    d = d.sort_values(["ticker","ts"])
    for x in ("bid","ask"): d[x+"_next"] = d.groupby("ticker")[x].shift(-1)
    d = d.dropna(subset=["px","vol"])
    d["delta"] = d.px - d.floor_strike; d["gap"] = d.delta.abs(); d["up"] = d.delta > 0
    d["yes"] = d.result == "yes"; d["win"] = d.up == d.yes
    d["cost"] = np.where(d.up, d.ask, 1 - d.bid)
    d["cost_next"] = np.where(d.up, d.ask_next, 1 - d.bid_next)
    d = d[(d.cost > 0) & (d.cost < 1) & (d.bid > 0) & (d.ask < 1)]
    d["mult"] = 1 / d.cost
    d["pnl"] = d.win - d.cost - fee(d.cost); d["day"] = pd.to_datetime(d.close_ts, unit="s").dt.date.astype(str)
    d["gross"] = d.win - d.cost
    return d
def boot(x, n=2000, seed=0):
    """95% interval for mean pnl per contract, resampling whole days."""
    g = x.groupby("day").pnl.agg(["sum","count"]).values; r = np.random.default_rng(seed)
    i = r.integers(0, len(g), (n, len(g))); s = g[i].sum(1); return np.percentile(s[:,0]/s[:,1], [2.5, 97.5])

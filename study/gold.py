"""Would the Main bot's idea have worked on Kalshi's 15-minute gold markets? The rules were fixed before looking.
The gold price is Kalshi's own live line, second by second. The last one before the close is the price Kalshi settles on.
uv run --no-sync python study/gold.py fetch     downloads the past weeks, slowly so the live bots aren't blocked (about 15 minutes, continues where it stopped)
uv run --no-sync python study/gold.py           runs the test"""
import sys, time, json, math, numpy as np, pandas as pd; sys.path[:0] = [".", "study"]
from common import D, fee, boot
G, SERIES = D/"gold", "KXGOLD15M"
def fetch(days=48, rate=1.3):
    from fetch import get, K; from fetch_long import v
    G.mkdir(exist_ok=True); (G/"lines").mkdir(exist_ok=True); (G/"quotes").mkdir(exist_ok=True); t0, cur, rows = int(time.time())-days*86400, None, []
    while True:
        j = get(f"{K}/markets", series_ticker=SERIES, limit=1000, min_close_ts=t0, max_close_ts=int(time.time()), **({"cursor": cur} if cur else {})); rows += j["markets"]; cur = j.get("cursor"); time.sleep(1/rate)
        if not cur or not j["markets"]: break
    m = pd.DataFrame(rows).reindex(columns=["ticker", "event_ticker", "close_time", "floor_strike", "expiration_value", "result", "volume_fp"]).drop_duplicates("ticker"); m = m[m.floor_strike.notna() & m.result.isin(["yes", "no"])]
    m["close_ts"] = pd.to_datetime(m.close_time, format="ISO8601").map(lambda x: int(x.timestamp())); m = m.sort_values("close_ts").reset_index(drop=True); m.to_parquet(G/"markets.parquet"); print("markets", len(m), m.close_time.min(), m.close_time.max(), flush=True)
    run = (m.close_ts.diff() > 900).cumsum()      # a pause starts a new batch, because Kalshi refuses very long stretches
    for b in (g.iloc[i:i+20] for _, g in m.groupby(run) for i in range(0, len(g), 20)):      # prices to buy and sell at, each minute
        f = G/"quotes"/f"{b.close_ts.min()}_{b.close_ts.max()}.parquet"
        if f.exists(): continue
        j = get(f"{K}/markets/candlesticks", market_tickers=",".join(b.ticker), start_ts=int(b.close_ts.min()-900), end_ts=int(b.close_ts.max()), period_interval=1); time.sleep(1/rate)
        pd.DataFrame([(k["market_ticker"], c["end_period_ts"], v(c, "yes_bid", "close"), v(c, "yes_ask", "close")) for k in j["markets"] for c in k["candlesticks"]], columns=["ticker", "ts", "bid", "ask"]).to_parquet(f)
    print("quotes done", flush=True); have, todo = set(), []      # each answer holds the hour before that market's close, so one an hour is enough
    for r in m.iloc[::-1].itertuples():
        if not all(t in have for t in range(r.close_ts-900, r.close_ts, 60)): todo.append(r); have |= set(range(r.close_ts-3600, r.close_ts, 60))
    for n, r in enumerate(todo):
        f = G/"lines"/f"{r.event_ticker}.parquet"
        if f.exists(): continue
        try: x = get(f"{K}/live_data/events/{r.event_ticker}")["live_data"]["details"]["timeseries"]
        except Exception as e: print("no line", r.event_ticker, type(e).__name__, flush=True); time.sleep(1/rate); continue
        pd.DataFrame([(int(p["t"]//1000), p["v"]) for p in x], columns=["t", "v"]).to_parquet(f); time.sleep(1/rate)
        if n % 100 == 0: print("lines", n, "of", len(todo), flush=True)
    print("done", flush=True)
if __name__ == "__main__" and sys.argv[1:2] == ["fetch"]: fetch()
# Fixed before looking at any result.
AHEAD, MOST, SPREAD = 1, 1/1.2, .0301
def table():
    m = pd.read_parquet(G/"markets.parquet"); q = pd.concat([pd.read_parquet(f) for f in sorted((G/"quotes").glob("*.parquet"))]).drop_duplicates(["ticker", "ts"]); s = pd.concat([pd.read_parquet(f) for f in sorted((G/"lines").glob("*.parquet"))]).drop_duplicates("t").set_index("t").v.astype(float).sort_index()
    grid = range(int(s.index.min()//60*60), int(s.index.max())+61, 60); c = s.reindex([t-1 for t in grid]); c.index = grid      # the price at the end of each minute, as Kalshi's candles have it
    r = np.log(c).diff(); vol = r.rolling(60, min_periods=30).std(); d = q.merge(m, on="ticker"); d["left"] = ((d.close_ts-d.ts)/60).round().astype(int); d = d[d.left.between(1, 14)].copy(); d["px"], d["vol"] = d.ts.map(c), d.ts.map(vol); d["vol"] *= d.px
    end = m.assign(line=m.close_ts.map(c), said=pd.to_numeric(m.expiration_value.astype(str).str.replace(",", ""), errors="coerce")).dropna(subset=["line", "said"]); off = (end.line-end.said).abs()
    print(f"{len(m)} gold markets, {m.close_time.min()[:10]} to {m.close_time.max()[:10]}. The line's last price against what Kalshi settled on, {len(end)} markets: within 1 cent {(off <= .0101).mean():.1%}, median ${off.median():.3f}, worst ${off.max():.2f}; same winner {((end.line.round(2) >= end.floor_strike) == (end.result == 'yes')).mean():.1%}")
    d = d.dropna(subset=["px", "vol"]); d = d[(d.vol > 0) & (d.bid > 0) & (d.ask < 1)]; d["gap"] = d.px-d.floor_strike; d["up"] = d.gap > 0; d["win"] = d.up == (d.result == "yes"); d["cost"] = np.where(d.up, d.ask, 1-d.bid); d["z"] = d.gap.abs()/(d.vol*np.sqrt(d.left)); d["pnl"] = d.win-d.cost-fee(d.cost); d["day"] = pd.to_datetime(d.close_ts, unit="s").dt.date.astype(str); d["spread"] = d.ask-d.bid
    return d.sort_values("ts")
def line(name, x):
    x = x.drop_duplicates("ticker")
    if len(x) < 10: print(f"  {name:44} {len(x)} bets"); return
    lo, hi = boot(x); print(f"  {name:44} {len(x):5} bets, won {x.win.mean():.1%}, needed {(x.cost+fee(x.cost)).mean():.1%}, {100*x.pnl.mean():+.2f}c a contract ({100*lo:+.1f} to {100*hi:+.1f})")
if __name__ == "__main__" and not sys.argv[1:]:
    d = table(); w = d[d.left.between(8, 11)]; ok = d[d.spread <= SPREAD]; print(f"buy and sell price 8 to 11 minutes left: median {100*w.spread.median():.1f}c apart, over 3c {(w.spread > SPREAD).mean():.1%}. A normal minute: ${w.vol.median():.2f}")
    main = ok[ok.left.between(8, 11) & (ok.z >= AHEAD) & (ok.cost < MOST)]; print("THE TEST"); line("main rule at Normal", main)
    print("Only for a feel, not used to choose anything")
    for k, a in dict(zip(["Very careful", "Careful", "Eager", "Very eager"], [1.5, 1.25, .75, .5])).items(): line(k, ok[ok.left.between(8, 11) & (ok.z >= a) & (ok.cost < MOST)])
    line("late: 1 to 5 left, 83.3c or more, 3 moves", ok[ok.left.between(1, 5) & (ok.z >= 3) & (ok.cost >= MOST)]); half = main.ts.median(); line("main rule, first half", main[main.ts < half]); line("main rule, second half", main[main.ts >= half])
    x = main.drop_duplicates("ticker"); print(f"  bets a day: {len(x)/d.day.nunique():.1f}; side Up {x.up.mean():.0%}")

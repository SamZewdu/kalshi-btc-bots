"""The Winners bot: follows the steadiest winners on Polymarket's Bitcoin 15-minute market, and buys the same side on Kalshi. No real money; places no orders, and real bets can't follow it.

Kalshi's public trades don't say who made them, so its winners can't be followed. Polymarket has nearly the same bet for the same 15 minutes, and every trade there is public with the wallet that made it. No login is needed for any of this.
Once a day it adds up what each wallet made over the past 30 days and picks the 20 that won most steadily. The 20 that made the most dollars were often just lucky with a few big bets, and copying them did worse. In each market it asks once a minute what they hold, and buys when enough of them lean the same way. The rule is locked, so every bet tests the same thing. See study/copy_winners.py.
The two markets can end differently when Bitcoin is very close to the target, because Polymarket goes by Chainlink's average price and Kalshi by CF Benchmarks'."""
import collections, csv, datetime as dt, json, math, threading, time, numpy as np, pandas as pd, requests
from concurrent.futures import ThreadPoolExecutor
from . import feeds, ledger
from .chance import blocked
from .strategy import ROOT, fee, load_config
CSV, PAGE, DAYS = ROOT/"data"/"winners_trades.csv", ROOT/"vault"/"Winners bot.md", ROOT/"data"/"winners"
GAMMA, TRADES = "https://gamma-api.polymarket.com/markets", "https://data-api.polymarket.com/v2/trades"
COLS = ["ticker", "entered", "side", "btc", "target", "gap", "minutes_left", "on_up", "on_down", "contracts", "cost", "multiplier", "fee", "result", "settled_at", "pnl", "eager"]
RULE = dict(top=20, back=30, busy=100, need=2, hold=5, first=11, last=3)      # how many winners; days they're picked on; markets they must have traded in those days; how many more on one side than the other; shares that count as a position; minutes left
DEFAULTS = dict(enabled=False, dollars_per_trade=10, max_loss_per_day=None, max_drop_from_peak=150)
SPREAD, JUDGE, SHARE = .03, 300, .8      # SHARE: of a winner's trades that must have arrived before it decides
CHOICES = [dict(name="Normal", does="Its settings are locked, so every bet tests the same rule.", past="On past markets it lost: 1.6¢ a contract after fees over 1,362 bets, about what random busy wallets lost. So expect it to lose slowly.")]
_s, _now = requests.Session(), {}      # its own connection; and the latest look, for the page
_s.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=10))

def settings(cfg): return {**DEFAULTS, **(cfg.get("winners_bot") or {})}

def ask(url, tries=6, **p):
    for n in range(tries):
        r = _s.get(url, params=p, timeout=20)
        if r.status_code != 429 and r.status_code < 500: break
        time.sleep(min(60, feeds.told_to_wait(requests.HTTPError(response=r)) or 2*n+1))
    r.raise_for_status(); return r.json()

# ---- who won: one small file a day, with what each wallet made in each market
def moved(x): return (1 if x["side"] == "BUY" else -1)*x["size"]*(1 if x["outcome"] == "Up" else -1)      # shares towards Up. Buying Down is the same as selling Up

def profits(trades, up_won):
    """{wallet: dollars made in this market, before Polymarket's fees}"""
    out = {}
    for x in trades: n = x["size"] if x["side"] == "BUY" else -x["size"]; out[x["proxy_wallet"]] = out.get(x["proxy_wallet"], 0)+n*(((x["outcome"] == "Up") == up_won)-x["price"])
    return out

def market_day(start):
    m = ask(GAMMA, slug=f"btc-updown-15m-{start}", closed="true")
    if not m: return []
    prices = [float(p) for p in json.loads(m[0]["outcomePrices"])]; trades, cur = [], None
    if sorted(prices) != [0, 1]: return []      # not settled one way or the other
    while True:
        d = ask(TRADES, condition=m[0]["conditionId"], limit=1000, taker_only="false", **({"cursor": cur} if cur else {})); trades += d["data"]; cur = d["pagination"]["next_cursor"]
        if not cur: break
    return [(start, w, round(p, 4)) for w, p in profits(trades, prices[0] == 1).items()]

def gather(day):
    """Saves one finished UTC day. day counts from 1970."""
    f = DAYS/f"{dt.date.fromordinal(719163+day)}.parquet"
    if f.exists(): return
    with ThreadPoolExecutor(4) as pool: rows = [r for x in pool.map(market_day, range(day*86400, day*86400+86400, 900)) for r in x]
    if len({r[0] for r in rows}) < 80: raise RuntimeError(f"only {len({r[0] for r in rows})} of 96 Polymarket markets on {f.stem}")
    DAYS.mkdir(parents=True, exist_ok=True); tmp = f.with_suffix(".tmp"); pd.DataFrame(rows, columns=["start", "wallet", "pnl"]).to_parquet(tmp); tmp.replace(f)

def rank(today):
    """The steadiest winners of the 30 days before `today`: [(wallet, dollars, markets)]. Steady means a high average per market, next to how much it swings."""
    fs = [f for d in range(today-RULE["back"], today) if (f := DAYS/f"{dt.date.fromordinal(719163+d)}.parquet").exists()]
    if len(fs) < RULE["back"]-2: return []      # too much is missing to say who won
    x = pd.concat([pd.read_parquet(f) for f in fs]).groupby("wallet").pnl.agg(["sum", "count", "std"]); x = x[(x["count"] >= RULE["busy"]) & (x["sum"] > 0) & (x["std"] > 0)]; x = x.assign(t=x["sum"]/(x["std"]*np.sqrt(x["count"]))).nlargest(RULE["top"], "t")
    return [(w, float(r["sum"]), int(r["count"])) for w, r in x.iterrows()]

def keep_up(stop=None):
    """In the background: the days that are missing, newest first, then a new ranking. A new day counts 15 minutes after midnight UTC, when its last market is settled."""
    while not (stop and stop.is_set()):
        try:
            today = int((time.time()-900)//86400)
            if _now.get("ranked") != today and settings(load_config())["enabled"]:
                for d in range(today-1, today-RULE["back"]-1, -1): gather(d)
                best = rank(today)
                if best: _now.update(best=best, ranked=today); print(f"  WINNERS BOT follows {len(best)} wallets, picked on the past {RULE['back']} days", flush=True)
                for f in DAYS.glob("*.parquet"):
                    if dt.date.fromisoformat(f.stem).toordinal()-719163 < today-RULE["back"]-10: f.unlink()
        except Exception as e: print(f"  winners bot: {type(e).__name__}: {e}", flush=True)
        time.sleep(60)

# ---- what they hold in this market
class Watch:
    """Each winner's trades in one market so far. It only asks for what is new since the last time."""
    def __init__(s, wallets, opened): s.wallets, s.slug, s.opened, s.seen, s.net, s.at, s.id = wallets, f"btc-updown-15m-{round(opened)}", opened, {}, {w: 0. for w in wallets}, {}, None
    def one(s, w):
        t, got, cur = time.time(), [], None
        while True:
            d = ask(TRADES, 2, user=w, condition=s.id, limit=1000, taker_only="false", start=int(s.at.get(w, s.opened-2*86400))-60, **({"cursor": cur} if cur else {})); got += d["data"]; cur = d["pagination"]["next_cursor"]
            if not cur: break
        same = collections.Counter((x["transaction_hash"], w, x["side"], x["outcome"], x["size"], x["price"]) for x in got if x["slug"] == s.slug)      # one transaction can hold the same fill twice
        for k, n in same.items():
            new = n-s.seen.get(k, 0)
            if new > 0: s.seen[k] = n; s.net[w] += new*moved(dict(side=k[2], outcome=k[3], size=k[4]))
        s.at[w] = t
    def refresh(s):
        """-> True if nearly everyone answered just now."""
        def safe(w):
            try: s.one(w)
            except Exception: pass
        if not s.id: s.id = ask(GAMMA, 2, slug=s.slug)[0]["conditionId"]
        t = time.time()
        with ThreadPoolExecutor(5) as p: list(p.map(safe, s.wallets))
        return sum(s.at.get(w, 0) >= t for w in s.wallets) >= SHARE*len(s.wallets)
    def count(s): return sum(n >= RULE["hold"] for n in s.net.values()), sum(n <= -RULE["hold"] for n in s.net.values())

def lean(up, down): return "up" if up-down >= RULE["need"] else "down" if down-up >= RULE["need"] else None

def known(ticker):
    """For the page: the latest count in this market."""
    return {k: _now[k] for k in ("up", "down", "at", "problem")} if _now.get("ticker") == ticker and time.time()-_now.get("at", 0) < 100 else None

def bet(mk, up, down, btc, b, o, now):
    """The bet it would make on these numbers, or None."""
    from .paper import fill
    side = lean(up, down); left = (mk["close_ts"]-now)/60
    if not side or not b["up"] or not b["down"] or b["up"][0][0]+b["down"][0][0]-1 > SPREAD+1e-9: return None
    n, cost = fill(b[side], o["dollars_per_trade"])
    if not cost or not .02 < cost < .98: return None
    return dict(ticker=mk["ticker"], entered=dt.datetime.now().astimezone().isoformat(timespec="seconds"), side=side, btc=round(btc, 2), target=mk["target"], gap=round(btc-mk["target"], 2), minutes_left=round(left, 2), on_up=up, on_down=down,
                contracts=n, cost=round(cost, 4), multiplier=round(1/cost, 3), fee=round(n*fee(cost), 4), result="", settled_at="", pnl="", eager="Normal")

def save(rows):
    CSV.parent.mkdir(exist_ok=True); tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV); page(rows)

def settle(rows):
    changed = False
    for r in rows:
        if r["result"]: continue
        res, val = feeds.result(r["ticker"])
        if res in ("yes", "no"): ledger.settle(r, res); r["settled_at"] = val; changed = True; print(f"  WINNERS BOT {r['ticker']} {r['result']} ${r['pnl']:+.2f}", flush=True)
    if changed: save(rows)

def page(rows):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; done = [r for r in rows if r["result"]]; n = len(done); k = sum(float(r["contracts"]) for r in done)
    out = ["# Winners bot", "", f"No real money, separate from the [[Scoreboard]]. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", "Sam asked for a bot that follows the biggest winners betting on the same market. Kalshi's public trades have no names, so it follows Polymarket's steadiest winners on the same 15 minutes of Bitcoin, and buys the same side on Kalshi. On past markets that lost about 1.6¢ a contract, see [[Copying winners]].", "", "## Its rule, locked", "",
           f"- **Who:** the {RULE['top']} wallets that won most steadily on Polymarket's Bitcoin 15-minute markets in the past {RULE['back']} days, out of those that traded at least {RULE['busy']} of them. Picked again every day.", f"- **When:** once a minute, with {RULE['first']} to {RULE['last']} minutes left. One bet per market, held to the end.", f"- **Side:** the side at least {RULE['need']} more of them hold than the other.", "- Real bets can't follow it.", "",
           "## Results", "", "| Finished bets | Won | Needed to break even | Profit | Per contract |", "|---|---|---|---|---|", f"| {n} | " + (f"{sum(r['result'] == 'won' for r in done)/n:.1%} | {sum(float(r['cost'])+fee(float(r['cost'])) for r in done)/n:.1%} | {cash(p := sum(float(r['pnl']) for r in done))} | {100*p/k:+.1f}¢ |" if n else "| | | |"), "", f"Don't read much into this before about {JUDGE} finished bets.", "",
           "## Latest bets", "", "| Time | Side | Winners on Up | On Down | Price | Minutes left | Result | Profit |", "|---|---|---|---|---|---|---|---|"]
    out += [f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {r['on_up']} | {r['on_down']} | {100*float(r['cost']):.1f}¢ | {float(r['minutes_left']):.0f} | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} |" for r in rows[::-1][:30]]
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def look(mk, w, o):
    """One look: what the winners hold, and the bet that follows from it."""
    ok = w.refresh(); up, down = w.count(); _now.update(ticker=mk["ticker"], up=up, down=down, at=time.time(), problem="" if ok else "Polymarket isn't answering")
    if not ok or not lean(up, down): return None
    btc, _ = feeds.coinbase(); return bet(mk, up, down, btc, feeds.book(mk["ticker"]), o, time.time())

def run(stop=None):
    rows, mk, w, last, seen = ledger.read(CSV), None, None, 0, set(); page(rows)
    while not (stop and stop.is_set()):
        try:
            o = settings(load_config()); now = time.time()
            if now-last > 30: settle(rows); last = now
            if o["enabled"] and _now.get("best"):
                if mk is None or now >= mk["close_ts"]: mk = None; mk = feeds.open_market(); seen = set(); w = mk and Watch([x[0] for x in _now["best"]], mk["close_ts"]-900)
                left = (mk["close_ts"]-time.time())/60 if mk else 0; k = math.ceil(left)
                if mk and RULE["last"] <= k <= RULE["first"] and k-left < .25 and k not in seen and not any(r["ticker"] == mk["ticker"] for r in rows):
                    seen.add(k); t = look(mk, w, o); why = t and blocked(o, rows, dt.date.today())
                    if why: print(f"  WINNERS BOT would buy {t['side']}, but: {why}", flush=True)
                    elif t: rows.append(t); save(rows); print(f"  WINNERS BOT buys {t['side']} x{t['contracts']} at {t['cost']}: {t['on_up']} winners on Up, {t['on_down']} on Down", flush=True)
        except Exception as e: print(f"  winners bot: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(1.5)

def start(): threading.Thread(target=keep_up, daemon=True).start(); threading.Thread(target=run, daemon=True).start()

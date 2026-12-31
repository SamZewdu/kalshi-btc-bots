"""The filtered Solo bot: the Solo bot's rule, but a model has to agree the bet is worth its price. No real money; places no orders.

In each market it takes the first moment the Solo rule would buy and asks the model once. The model starts from Kalshi's price and corrects it with trends, order flow, futures, options, Ethereum and Solana (bot/filter_signals.py). It buys if the chance beats the cost and the fee, and otherwise leaves the market alone.
It writes down the bets it turns down as well, because the test is whether those do worse. The rule and the model are locked: taught on Bitcoin in 2024 and 2025 and on past Kalshi markets up to 27 Dec 2026. See research/lead.py."""
import csv, datetime as dt, math, threading, time, numpy as np
from . import feeds, filter_signals, ledger, predict, solo
from .chance import blocked
from .strategy import ROOT, fee, load_config
MODEL, CSV, LOOKS, PAGE = ROOT/"bot"/"filter_model.npz", ROOT/"data"/"filter_trades.csv", ROOT/"data"/"filter_looks.csv", ROOT/"vault"/"Filtered Solo bot.md"
COLS = ["ticker", "entered", "rule", "side", "btc", "target", "gap", "minutes_left", "ahead", "chance", "edge", "contracts", "cost", "multiplier", "fee", "result", "settled_at", "pnl", "eager", "need"]
LOOK = ["ticker", "entered", "side", "gap", "minutes_left", "kalshi", "push", "chance", "edge", "contracts", "cost", "fee", "said", "result", "settled_at", "pnl"]      # every bet the Solo rule offered, and what the filter said
DEFAULTS = dict(enabled=False, dollars_per_trade=10, max_loss_per_day=None, max_drop_from_peak=150)
CHOICES = [dict(name="Normal", does="Its settings and model are locked, so every bet tests the same thing.", past="On past markets: about 4 bets a day, made about 4¢ a contract after fees. It was picked after many tries, so luck could still explain it.")]
_model, _now = {}, {}      # the model once it's read, and the latest look, which the page uses too

def settings(cfg): return {**DEFAULTS, **(cfg.get("filter_bot") or {})}
def model():
    if not _model:
        with np.load(MODEL) as f: _model.update({k: f[k] for k in f.files})
    return _model
def logit(p): return math.log(p/(1-p))

def trees(x):
    """What the 150 small trees say together about one row."""
    m = model(); node = np.zeros(len(m["cut"]), int); i = np.arange(len(node))
    while not (done := m["leaf"][i, node] == 1).all():
        v = x[m["feature"][i, node]]; left = np.where(np.isnan(v), m["nan_left"][i, node] == 1, v <= m["cut"][i, node]); node = np.where(done, node, np.where(left, m["left"][i, node], m["right"][i, node]))
    return float(m["base"]+m["value"][i, node].sum())

def push(now, target, left):
    """How far the signals move the chance of Up. now is the last row of filter_signals.build(), target is Binance's own price when the market opened, left is whole minutes."""
    m = model(); s, p = float(now["s"]), float(now["p"]); z = max(-6., min(6., (p-target)/(s*math.sqrt(left-2/3)))); z = float(np.float32(z)); t = (left-7)/7
    start = float(np.dot(m["start"][:5], [z, z*t, z*abs(z), z*math.log(s/p*2000), z**3/20])+m["start"][5]); x = np.array([start, left, z, *(now[k] for k in m["names"])], "float32").astype(float)
    p = min(.998, max(.002, 1/(1+math.exp(-trees(x))))); return logit(p)-start

def chance(gap, left, mid, e, v):
    """The chance of Up: Kalshi's price for Up, corrected. e comes from predict.extras(), v from push()."""
    q = logit(max(.004, min(.996, mid))); t = (left-7)/7; x = [1, t]
    for a in (q, q*abs(q)/3, predict.clip((gap+e["basis"])/(e["move"]*math.sqrt(max(left-1+1/3, .1))), 6), predict.clip(e["basis"]/e["move"], 3), e["split"], v): x += [a, a*t]
    return 1/(1+math.exp(-(q+float(np.dot(x, model()["blend"])))))

def prepare(mk, k):
    """The slow part of a look: everything but Coinbase's and Kalshi's price right now."""
    at = int(time.time()//60*60); have = filter_signals.refresh(at); opened = round(mk["close_ts"]-900); b = have["btc"]; m = model()
    if opened not in b.index: raise RuntimeError("no Binance price for the start of this market")
    e = predict.gather(mk)
    if not e: raise RuntimeError("too few Coinbase or Bitstamp prices")
    v = push(filter_signals.build(have, m["charts"], m["after"]).iloc[-1], (b.open[opened]+b.close[opened])/2, k); _now.update(ticker=mk["ticker"], at=time.time(), e=e, push=v); return e, v

def known(ticker):
    """For the page: the latest look at this market, and what the filter said if it has decided."""
    if _now.get("ticker") != ticker: return None
    return dict(said=_now.get("said"), **({k: _now[k] for k in ("e", "push")} if time.time()-_now.get("at", 0) < 100 else {}))

def look(mk, k, o, ready):
    """One look at the live market with k whole minutes left. ready is what prepare() gave, or None. -> the Solo rule's bet with the filter's answer, or None if the Solo rule wouldn't buy."""
    from .paper import fill
    btc, at = feeds.coinbase(); past = feeds.minutes(); b = feeds.book(mk["ticker"]); now = time.time()
    if now-at > solo.MAX_AGE: return None
    t = solo.trends(past, btc, now); left = (mk["close_ts"]-now)/60; gap = btc-mk["target"]
    if not t or not gap or not b["up"] or not b["down"] or b["up"][0][0]+b["down"][0][0]-1 > solo.SPREAD+1e-9: return None
    side = "up" if gap > 0 else "down"; n, cost = fill(b[side], o["dollars_per_trade"]); c = solo.checks(gap, left, t, cost)
    if not solo.happy(c): return None
    mid = predict.middle(b); p = chance(gap, k, mid, *ready) if ready else None; q = None if p is None else p if side == "up" else 1-p; edge = None if q is None else q-cost-fee(cost)
    return dict(ticker=mk["ticker"], entered=dt.datetime.now().astimezone().isoformat(timespec="seconds"), rule="filter", side=side, btc=round(btc, 2), target=mk["target"], gap=round(gap, 2), minutes_left=round(left, 2), ahead=round(c["far"], 2), kalshi=round(mid, 4), push="" if p is None else round(ready[1], 4), chance="" if q is None else round(q, 4), edge="" if q is None else round(edge, 4),
                contracts=n, cost=round(cost, 4), multiplier=round(1/cost, 3), fee=round(n*fee(cost), 4), said="no data" if q is None else "yes" if edge > 0 else "no", result="", settled_at="", pnl="", eager="Normal", need=round(solo.RULE["ahead"]*t["move"]*math.sqrt(left), 2))

def write(path, cols, rows):
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    tmp.replace(path)
def save(rows, looks): write(CSV, COLS, rows); write(LOOKS, LOOK, looks); page(rows, looks)

def settle(rows, looks):
    ended = {}
    for t in {r["ticker"] for r in rows+looks if not r["result"]}:
        res, val = feeds.result(t)
        if res in ("yes", "no"): ended[t] = res, val
    for r in rows+looks:
        if not r["result"] and r["ticker"] in ended: ledger.settle(r, ended[r["ticker"]][0]); r["settled_at"] = ended[r["ticker"]][1]
    for r in rows:
        if r["ticker"] in ended: print(f"  FILTERED SOLO BOT {r['ticker']} {r['result']} ${r['pnl']:+.2f}", flush=True)
    if ended: save(rows, looks)

def compare(looks):
    """[(what, bets, won, cents a contract)] for the bets the filter took and the ones it turned down."""
    out = []
    for said, what in (("yes", "Said yes"), ("no", "Said no")):
        d = [r for r in looks if r["said"] == said and r["result"]]; out.append((what, len(d), sum(r["result"] == "won" for r in d)/len(d) if d else None, 100*sum(float(r["pnl"])/float(r["contracts"]) for r in d)/len(d) if d else None))
    return out
def marks(rows, looks, o):
    a, b = compare(looks); return solo.marks(rows, o)+[[len(rows) >= solo.BETS and b[1] >= 100 and a[3] > b[3], "The bets it turned down did worse than the ones it made, with at least 100 turned down", f"{a[3]:+.1f}¢ against {b[3]:+.1f}¢ a contract" if a[1] and b[1] else "too early to say"]]

def page(rows, looks):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; o = settings(load_config()); done = [r for r in rows if r["result"]]; n = len(done); lost = sum(r["said"] == "no data" for r in looks)
    out = ["# Filtered Solo bot", "", f"No real money. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "", "The [[Solo bot]]'s rule, with a model that has to agree each bet is worth its price. It tests the one lead from the [[Wider signal search]] on new markets.", "", "## Its rule, locked", "",
           "- **When and which side:** the first moment in a market when the Solo bot's rule would buy. It asks the model once.", "- **The filter:** starts from Kalshi's price and corrects it with trends (EMA, SMA and more), order flow, futures, options, Ethereum and Solana.", "- **Buys:** if that chance beats the cost and the fee. If not, it leaves the market alone.", "- It has no slider and doesn't learn any more.", "",
           "## Results", "", "| Finished bets | Won | Needed to break even | Profit |", "|---|---|---|---|", f"| {n} | " + (f"{sum(r['result'] == 'won' for r in done)/n:.1%} | {sum(float(r['cost'])+fee(float(r['cost'])) for r in done)/n:.1%} | {cash(sum(float(r['pnl']) for r in done))} |" if n else "| | |"), "",
           "## Does the filter work?", "", "On past markets, its yes made +4.3¢ a contract and its no lost 1.3¢.", "", "| The filter | Bets | Won | A contract |", "|---|---|---|---|", *[f"| {w} | {k} | " + (f"{100*p:.1f}% | {c:+.1f}¢ |" if k else "| |") for w, k, p, c in compare(looks)], "", *([f"It couldn't decide {lost} times, because a price was missing. It never buys then.", ""] if lost else []),
           "## Pass marks before real money", "", *[f"- [{'x' if ok else ' '}] {what} ({how})" for ok, what, how in marks(rows, looks, o)], "", "Even with all of them ticked, real money is the owner's decision.", "", "## Latest answers", "", "| Time | Side | Minutes left | Gap | Price | Its chance | The filter | Result |", "|---|---|---|---|---|---|---|---|"]
    for r in looks[::-1][:40]: g = float(r["gap"]); out.append(f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {float(r['minutes_left']):.0f} | {'-' if g < 0 else '+'}${abs(g):.0f} | {100*float(r['cost']):.1f}¢ | " + (f"{float(r['chance']):.0%}" if r["chance"] != "" else "") + f" | {r['said']} | {r['result'] or 'open'} |")
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def turn(mk, k, left, o, rows, looks):
    """One minute's look. True when this minute is dealt with, False to try again in a moment because prices are still coming in."""
    try: ready = prepare(mk, k)
    except Exception as e:
        if k-left < .17: return False
        print(f"  filtered solo bot: {type(e).__name__}: {e}", flush=True); ready = None
    t = look(mk, k, o, ready)
    if not t: return True
    looks.append(t); _now.update(ticker=mk["ticker"], said=t["said"]); why = t["said"] == "yes" and blocked(o, rows, dt.date.today())
    if t["said"] == "yes" and not why: rows.append(dict(t))
    save(rows, looks); say = f"{t['side']} at {t['cost']}"
    print(f"  FILTERED SOLO BOT would buy {say}, but: {why}" if why else f"  FILTERED SOLO BOT buys {say}: chance {t['chance']:.1%}" if t["said"] == "yes" else f"  FILTERED SOLO BOT turns down {say}: " + (f"chance {t['chance']:.1%}" if t["said"] == "no" else "prices were missing"), flush=True); return True

def run(stop=None):
    rows, looks, mk, last, seen, warm = ledger.read(CSV), ledger.read(LOOKS), None, 0, set(), 0; page(rows, looks)
    while not (stop and stop.is_set()):
        try:
            if time.time()-last > 30: last = time.time(); settle(rows, looks)
            if mk is None or time.time() >= mk["close_ts"]: mk = None; mk = feeds.open_market(); seen = set(); _now.clear(); _now.update(ticker=mk and mk["ticker"], said=next((r["said"] for r in looks if mk and r["ticker"] == mk["ticker"]), None))
            left = (mk["close_ts"]-time.time())/60 if mk else 0; k = math.ceil(left); o = settings(load_config()); R = solo.RULE
            if o["enabled"] and mk and not _now["said"]:
                if R["last"] <= k <= R["first"] and k-left < .25 and k not in seen:
                    if turn(mk, k, left, o, rows, looks): seen.add(k)
                elif left > R["first"]+.1 and time.time()-warm > 300: warm = time.time(); filter_signals.refresh(int(time.time()//60*60))      # two weeks of prices, before they're needed
        except Exception as e: print(f"  filtered solo bot: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(1.5)

def start(): threading.Thread(target=run, daemon=True).start()

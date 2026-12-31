"""The AI suggestion: which way BTC will end when the 15-minute market closes, how sure it is, and what it's looking at. It places nothing.

It's a small model that runs on this Mac. It starts from what 17,000 past markets taught it (study/ai_teach.py) and learns again after every market that finishes.
Every suggestion and every indicator is written down before the result is known: data/ai_log.csv and data/ai_indicators.csv."""
import csv, datetime as dt, json, math, threading, time, numpy as np
from statistics import NormalDist
from . import feeds, ledger
from .strategy import ROOT, fee
MODEL, LOG, SIGNS, WAITING, PAGE = ROOT/"bot"/"ai_model.json", ROOT/"data"/"ai_log.csv", ROOT/"data"/"ai_indicators.csv", ROOT/"data"/"ai_waiting.json", ROOT/"vault"/"AI suggestions.md"
OWN = ["zz", "r1n", "r5n", "r15n", "r60n", "ema", "rsi", "range", "newhi", "flow"]      # what BTC itself is doing
FULL = OWN+["q", "dq"]                                                                   # the same, plus what Kalshi's traders think
BOOST = 4            # one new look counts as much as four old ones. On past markets this learned best without chasing luck
CLOSE = .05          # within 5 points of a coin flip it says "too close to call"
COLS = ["ticker", "at", "minutes_left", "btc", "target", "gap", "chance", "used", "starting", "learned", "without_kalshi", "kalshi", "up_cost", "down_cost", *FULL, "result"]
SIGN = ["ticker", "at", "minutes_left", "indicator", "side", "btc", "kalshi", "result"]
KINDS = {"cross": ("Crossed above the target", "Crossed below the target", "BTC moved to the other side of the target"), "high": ("New 1-hour high", "New 1-hour low", "BTC went past its highest or lowest price of the past hour"),
         "fast": ("Fast jump", "Fast drop", "BTC moved at least twice its usual minute"), "run": ("Strong 5-min climb", "Strong 5-min slide", "BTC kept going one way for five minutes"),
         "turn": ("Trend turned up", "Trend turned down", "The 5-minute average crossed the 15-minute average"), "crowd": ("Traders jumped to Up", "Traders jumped to Down", "Kalshi's price moved 20 cents or more in a minute"),
         "flow": ("Heavy buying", "Heavy selling", "Most of a busy minute on Coinbase was one-sided")}
_lock, _mind = threading.Lock(), {}

# ---- measuring

def sd(move, left):
    """How far the final price normally lands from here, in dollars. Kalshi settles on the average of the last 60 seconds, which moves less than the price does."""
    return move*(math.sqrt(left-1+1/3) if left >= 1 else math.sqrt(max(left, .03)**3/3))

def heading(price, line, left, close):
    """Where the average that decides the bet is heading. In the last minute part of it is already fixed."""
    if left >= 1: return price
    known = [p for t, p in line if t >= close-60]; return (sum(known)/len(known))*(1-left)+price*left if known else price

def kalshi_mid(b):
    """Kalshi's price for Up, halfway between buying and selling. None if nobody is there or the two are far apart."""
    up, down = (b[s][0][0] if b[s] else 1. for s in ("up", "down"))
    return None if up+down-1 > .1 or not (b["up"] or b["down"]) else max(.004, min(.996, (up+1-down)/2))

def measure(m, mid, now):
    """Every number the model looks at, measured the same way as on past markets. None until there's enough to go on."""
    line, move, left = m["coinbase"], m.get("move"), max(0, (m["close"]-now)/60)
    if not line or not move or not m.get("middle"): return None
    pts = [(t, p) for t, p, _ in m["minutes"] if t < line[0][0]]+[(t, p) for t, p in line]; T, P = np.array(pts).T
    if T[0] > now-61*60: return None
    c = np.interp(now-60*np.arange(75, -1, -1.), T, P); d = np.diff(c); r = lambda n: float(np.clip((c[-1]-c[-1-n])/(move*math.sqrt(n)), -5, 5)); up, dn = np.clip(d[-14:], 0, None).mean(), np.clip(-d[-14:], 0, None).mean()
    def ema(span): w = (1-2/(span+1))**np.arange(len(c)-1, -1, -1.); return float((w*c).sum()/w.sum())
    hi, lo, price = c[-60:].max(), c[-60:].min(), m["middle"][-1][1]; q = lambda p: math.log(p/(1-p)); before = [p for t, p in m["mids"] if now-80 <= t <= now-55]; past = [(s, n) for t, s, n in m["tape"] if t > now-60]; size = sum(n for _, n in past)
    return dict(zz=float(np.clip((heading(price, m["middle"], left, m["close"])-m["target"])/sd(move, left), -6, 6)), r1n=r(1), r5n=r(5), r15n=r(15), r60n=r(60), ema=float(np.clip((ema(5)-ema(15))/move, -5, 5)), rsi=float(4*(up/(up+dn)-.5)) if up+dn else 0.,
                range=float(2*((c[-1]-lo)/(hi-lo)-.5)) if hi > lo else 0., newhi=float(c[-1] >= hi)-float(c[-1] <= lo), flow=sum(s*n for s, n in past)/size if size else 0., q=q(mid), dq=float(np.clip(q(mid)-q(before[-1]), -3, 3)) if before else 0.,
                price=price, left=left, dollars={n: float(c[-1]-c[-1-n]) for n in (1, 5, 15, 60)}, size=size)

def spread_out(f, names, left):
    """Each number on its own and again scaled by the time left, so it can matter more early or late."""
    t, out = max(left, 1)/10, [1.]
    for k in names: v = f[k]; out += [v, v*t]+([v*abs(v)/3] if k in ("zz", "q") else [])
    return out

def ahead(price, target, p, wide):
    """Where the AI thinks the line ends, and the range it should land in about 8 times in 10. On 2,691 past looks 85% did (study/heading_line.py).
    It starts from the price now and leans at most a quarter of a normal move towards the AI's side. Leaning further, or carrying the trend on, missed by more."""
    end = target+wide*NormalDist().inv_cdf(max(.005, min(.995, p))); end = max(price-.25*wide, min(price+.25*wide, end)); return dict(price=round(price, 2), end=round(end, 2), low=round(end-1.2816*wide, 2), high=round(end+1.2816*wide, 2))

def chance(x, w): return 1/(1+math.exp(-max(-30, min(30, float(np.dot(x, w))))))

# ---- learning

def fit(A, y, start, hold, weight=1., steps=12):
    """The weights that explain the results best without straying from `start` more than the evidence allows."""
    w = start.copy()
    for _ in range(steps):
        p = 1/(1+np.exp(-np.clip(A@w, -30, 30))); step = np.linalg.solve(weight*A.T@(A*(p*(1-p))[:, None])+hold, weight*A.T@(y-p)-hold@(w-start)); w = w+step
        if np.abs(step).max() < 1e-7: break
    return w

def model():
    j = json.loads(MODEL.read_text()); return {k: (np.array(j[k]["weights"]), np.array(j[k]["hold"])) for k in ("own", "full")}, j["past"]

def learn(rows=None):
    """Learns again from every finished look so far. The log is the memory, so nothing is lost when the bot restarts."""
    rows = ledger.read(LOG) if rows is None else rows; start, past = model(); new = dict(start={k: v[0] for k, v in start.items()}, past=past, markets=len({r["ticker"] for r in rows}), at=time.time())
    y = np.array([float(r["result"] == "yes") for r in rows]); left = [float(r["minutes_left"]) for r in rows]; f = [{k: float(r[k]) for k in FULL} for r in rows]
    for k, names in (("own", OWN), ("full", FULL)): new[k] = fit(np.array([spread_out(a, names, b) for a, b in zip(f, left)]), y, start[k][0], start[k][1]/BOOST) if rows else start[k][0]
    recent = set(list(dict.fromkeys(r["ticker"] for r in rows))[-200:]); miss = lambda c: sum((float(r[c])-(r["result"] == "yes"))**2 for r in rows if r["ticker"] in recent)
    new["use"] = "learned" if rows and miss("learned") <= miss("starting") else "starting"      # what it learned only counts while it's been at least as accurate
    new["summary"] = summary(rows, ledger.read(SIGNS), new)
    with _lock: _mind.clear(); _mind.update(new)
    return new

def mind():
    if not _mind: learn()
    return _mind

# ---- the suggestion

def readings(m, f, mid):
    """What it's looking at, in words. dir is 1 for Up, -1 for Down, 0 for neither."""
    usd = lambda v: f"${abs(v):,.0f}"; way = lambda v, small: 0 if abs(v) < small else 1 if v > 0 else -1; g = f["price"]-m["target"]; d = f["dollars"]; out = []; add = lambda name, text, side: out.append(dict(name=name, text=text, dir=side))
    live = [L[-1][1] for L in [m["coinbase"], *m["sources"].values()] if L and L[-1][0] > m["middle"][-1][0]-25]; above = sum(p > m["target"] for p in live)
    add("Distance", f"{usd(g)} {'above' if g > 0 else 'below'} the target. It normally moves about {usd(sd(m['move'], f['left']))} in the time left", way(f["zz"], .15))
    add("Kalshi's traders", f"Give Up a {100*mid:.0f}% chance", way(mid-.5, .03))
    add("Exchanges", f"{above} of {len(live)} are above the target", way(above/len(live)-.5, .2) if live else 0)
    for n, name in ((5, "Past 5 minutes"), (15, "Past 15 minutes"), (60, "Past hour")): add(name, f"{'Up' if d[n] > 0 else 'Down'} {usd(d[n])}" if abs(d[n]) >= .5 else "Flat", way(f[f"r{n}n"], .5))
    add("Trend", "Its 5-minute average is "+("close to" if abs(f["ema"]) < .15 else "above" if f["ema"] > 0 else "below")+" its 15-minute average", way(f["ema"], .15))
    add("Buying and selling", f"{50+50*abs(f['flow']):.0f}% of the past minute on Coinbase was {'buying' if f['flow'] >= 0 else 'selling'}" if f["size"] else "No trades in the past minute", way(f["flow"], .25)); return out

def suggest(m, b, now):
    """The suggestion for this second."""
    mid = kalshi_mid(b); f = mid and measure(m, mid, now)
    if not f: return dict(at=now, problem="Kalshi's prices are too far apart to judge" if mid is None else "Collecting prices"), None
    z = mind(); x, own = spread_out(f, FULL, f["left"]), spread_out(f, OWN, f["left"]); start, learned = chance(x, z["start"]["full"]), chance(x, z["full"]); p = learned if z["use"] == "learned" else start; side = "up" if p >= .5 else "down"; sure = max(p, 1-p); cost = b[side][0][0] if b[side] else None
    return dict(at=now, problem="", up=round(p, 4), side=side, sure=round(sure, 4), call=side if sure >= .5+CLOSE else "", kalshi=round(mid, 4), own=round(chance(own, z["own"]), 4), cost=cost, fee=fee(cost) if cost else 0, worth=round(100*(sure-cost-fee(cost)), 2) if cost else None, ahead=ahead(heading(f["price"], m["middle"], f["left"], m["close"]), m["target"], p, sd(m["move"], f["left"])), readings=readings(m, f, mid)), \
        dict(f, start=start, learned=learned, own=chance(own, z["own"]), chance=p, used=z["use"], mid=mid)

def shown(m, f, was):
    """Which indicators just showed up, checked once a minute against the minute before. -> [(kind, 1 or -1)]"""
    s = lambda v: 1 if v > 0 else -1; out = []; g = f["price"]-m["target"]; w = was or {}
    if was and s(g) != s(was["price"]-m["target"]) and abs(g) >= .25*m["move"]: out.append(("cross", s(g)))
    if f["newhi"] and w.get("newhi", 0) != f["newhi"]: out.append(("high", s(f["newhi"])))
    if abs(f["r1n"]) >= 2: out.append(("fast", s(f["r1n"])))
    if was and abs(f["r5n"]) >= 1.5 > abs(was["r5n"]): out.append(("run", s(f["r5n"])))
    if was and abs(f["ema"]) >= .15 > abs(was["ema"]): out.append(("turn", s(f["ema"])))
    if was and abs(f["mid"]-was["mid"]) >= .2: out.append(("crowd", s(f["mid"]-was["mid"])))
    if abs(f["flow"]) >= .6 and f["size"] >= 1.5*usual_size(m): out.append(("flow", s(f["flow"])))
    return out

def usual_size(m): v = sorted(x[2] for x in m["minutes"][-61:-1]); return v[len(v)//2] if v else 1e9

def watch(m, b, now):
    """Called by the page's own loop with fresh prices: updates the suggestion, and once a minute writes down what it said."""
    mid = kalshi_mid(b)
    if mid: m["mids"] = [x for x in m["mids"] if x[0] > now-200]+[[now, mid]]
    out, f = suggest(m, b, now); m["ai"] = out
    if not f: return
    k = math.ceil(f["left"]); L = m["ai_line"]; m["ai_line"] = (L[:-1] if len(L) > 1 and now-L[-2][0] < 4 else L)+[[round(now, 1), out["up"], out["kalshi"]]]      # a point every 4 seconds is plenty
    if not (1 <= k <= 14 and k-f["left"] < .25) or k in m["ai_seen"]: return
    was = m.get("ai_was"); was = was if was and was["k"] == k+1 else None; stamp = dt.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds"); cost = lambda s: b[s][0][0] if b[s] else ""; gap = round(f["price"]-m["target"], 2)
    look = dict(ticker=m["ticker"], at=stamp, minutes_left=round(f["left"], 2), btc=round(f["price"], 2), target=m["target"], gap=gap, chance=round(f["chance"], 4), used=f["used"], starting=round(f["start"], 4), learned=round(f["learned"], 4), without_kalshi=round(f["own"], 4), kalshi=round(mid, 4),
                up_cost=cost("up"), down_cost=cost("down"), **{x: round(f[x], 4) for x in FULL}, result="")
    new = [dict(kind=x, side="up" if s > 0 else "down", at=round(now, 1), price=round(f["price"], 2), name=KINDS[x][s < 0]) for x, s in shown(m, f, was)]
    signs = [dict(ticker=m["ticker"], at=stamp, minutes_left=round(f["left"], 2), indicator=e["kind"], side=e["side"], btc=e["price"], kalshi=round(mid if e["side"] == "up" else 1-mid, 4), result="") for e in new]
    m["ai_seen"] = m["ai_seen"]+[k]; m["events"] = m["events"]+new; m["ai_was"] = dict(k=k, **{x: f[x] for x in ("price", "newhi", "r5n", "ema", "mid")})
    with _lock: w = waiting(); w["looks"].append(look); w["signs"] += signs; keep(w)

# ---- the log

def waiting():
    try: w = json.loads(WAITING.read_text()); return dict(looks=list(w["looks"]), signs=list(w["signs"]))
    except (OSError, ValueError, KeyError, TypeError): return dict(looks=[], signs=[])

def keep(w): tmp = WAITING.with_suffix(".tmp"); tmp.write_text(json.dumps(w)); tmp.replace(WAITING)

def add(path, cols, rows):
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, cols)
        if new: w.writeheader()
        w.writerows(rows)

def settle():
    """Asks Kalshi how finished markets ended and moves their looks to the log. True if there was something new to learn."""
    ended = {}
    for t in {r["ticker"] for r in waiting()["looks"]}:
        try: res, _ = feeds.result(t)
        except Exception: continue
        if res in ("yes", "no"): ended[t] = res
    if not ended: return False
    with _lock:      # written down first and only then taken off the waiting list, so nothing gets lost. A market already in the log isn't added twice
        w = waiting(); known = {r["ticker"] for r in ledger.read(LOG)}; done = lambda k: [{**r, "result": ended[r["ticker"]]} for r in w[k] if r["ticker"] in ended and r["ticker"] not in known]
        add(SIGNS, SIGN, done("signs")); add(LOG, COLS, done("looks")); keep({k: [r for r in v if r["ticker"] not in ended] for k, v in w.items()})
    return True

def summary(rows, signs, z):
    """How it's done so far, for the page and the vault."""
    by = {}
    for r in rows: by.setdefault(r["ticker"], []).append(r)
    right = lambda r, c: (float(r[c]) >= .5) == (r["result"] == "yes"); at = lambda L, k: next((r for r in L if math.ceil(float(r["minutes_left"])) == k), None); out = dict(markets=len(by), looks=len(rows), use=z["use"], past=z["past"], at={}, log=[], indicators=[])
    for k in (10, 5, 2): x = [r for L in by.values() if (r := at(L, k))]; out["at"][k] = dict(n=len(x), ai=sum(right(r, "chance") for r in x), kalshi=sum(right(r, "kalshi") for r in x))
    for c in ("chance", "kalshi", "starting", "learned"): out["miss_"+c] = sum((float(r[c])-(r["result"] == "yes"))**2 for r in rows)/len(rows) if rows else None
    mine = {}
    for r in signs: mine.setdefault(r["ticker"], []).append(r)
    for t, L in list(by.items())[::-1][:200]:
        out["log"].append(dict(ticker=t, target=float(L[0]["target"]), result="up" if L[0]["result"] == "yes" else "down", calls={k: float(r["chance"]) if (r := at(L, k)) else None for k in (10, 5, 2)}, kalshi={k: float(r["kalshi"]) if (r := at(L, k)) else None for k in (10, 5, 2)},
                               signs=[dict(name=KINDS[r["indicator"]][r["side"] == "down"], side=r["side"], left=float(r["minutes_left"])) for r in mine.get(t, []) if r["indicator"] in KINDS]))
    for k, (_, _, what) in KINDS.items():
        x = [r for r in signs if r["indicator"] == k]; out["indicators"].append(dict(kind=k, name=" / ".join(KINDS[k][:2]), what=what, past=z["past"]["indicators"].get(k), n=len(x), right=sum((r["side"] == "up") == (r["result"] == "yes") for r in x), kalshi=sum(float(r["kalshi"]) for r in x)/len(x) if x else None))
    return out

def page(s):
    """The same log as a page in the Obsidian vault."""
    from .view import close_of
    pct = lambda a, n: f"{a} of {n} ({a/n:.0%})" if n else "none yet"; arrow = lambda p: "" if p is None else f"{'▲ Up' if p >= .5 else '▼ Down'} {min(.99, max(p, 1-p)):.0%}"; ok = lambda p, r: "" if p is None else " ✓" if (p >= .5) == (r == "up") else " ✕"; P = s["past"]; few = s["markets"] < 100
    out = ["# AI suggestions", "", f"Which way the AI said each 15-minute market would end, written down before the result was known. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "",
           f"**{'Too early to judge: ' if few else ''}{s['markets']:,} live market{'' if s['markets'] == 1 else 's'} so far.** On {P['markets']:,} past markets it was right as often as Kalshi's own price and no more. So it can tell you which way a market leans, but that hasn't been enough to beat the price you pay.", "",
           "| Minutes left | AI was right | Kalshi's favorite was right | AI on past markets | Kalshi on past markets |", "|---|---|---|---|---|"]
    for k in (10, 5, 2): a = s["at"][k]; h = P["right"][str(k)]; out.append(f"| {k} | {pct(a['ai'], a['n'])} | {pct(a['kalshi'], a['n'])} | {h[0]:.0%} | {h[1]:.0%} |")
    out += ["", "## Is it getting better?", "", "After each market it learns again from everything in its log. A new market counts four times as much as an old one.", ""]
    out += [f"Average miss on live markets, where lower is better: **{s['miss_learned']:.4f}** with what it has learned here, **{s['miss_starting']:.4f}** without, **{s['miss_kalshi']:.4f}** for Kalshi's price. "+("It's using what it learned." if s["use"] == "learned" else "What it learned here hasn't helped yet, so it's using its starting knowledge.")] if s["looks"] else ["Nothing finished yet."]
    out += ["", "## Indicators", "", "How often the market ended the way each one pointed. An indicator only helps if it was right more often than Kalshi's price already said.", "", "| Indicator | What it means | Past markets | Kalshi's price said | Live |", "|---|---|---|---|---|"]
    for i in s["indicators"]: h = i["past"]; out.append(f"| {i['name']} | {i['what']} | "+(f"{h['right']:.1%} of {h['n']:,} | {h['kalshi']:.1%}" if h else "no history | ")+f" | {pct(i['right'], i['n'])} |")
    out += ["", "## Log", "", "| Closed | 10 min left | 5 min left | 2 min left | Ended | Indicators |", "|---|---|---|---|---|---|"]
    for r in s["log"][:100]: out.append(f"| {dt.datetime.fromtimestamp(close_of(r['ticker'])):%b %-d, %-I:%M %p} | "+" | ".join(arrow(r["calls"][k])+ok(r["calls"][k], r["result"]) for k in (10, 5, 2))+f" | {'▲ Up' if r['result'] == 'up' else '▼ Down'} | {', '.join(x['name'] for x in r['signs'])} |")
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def run(stop=None):
    first = True
    while not (stop and stop.is_set()):
        try:
            if settle() or first: first = False; page(learn()["summary"])
        except Exception as e: print(f"  AI: {type(e).__name__}: {e}", flush=True)
        time.sleep(15)

def start(): threading.Thread(target=run, daemon=True).start()

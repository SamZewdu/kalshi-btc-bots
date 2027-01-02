"""Turn the pretend trades so far into a page of graphs in the Obsidian vault: vault/Trade report.md. Also saves the same numbers in data/report."""
import datetime as dt, itertools, json, random
from . import ledger, limit, feeds, real
from .strategy import ROOT, fee
OUT, PICS = ROOT/"data"/"report", ROOT/"vault"/"charts"
INK, SOFT, GRID, BLUE, ORANGE, RED = "#191919", "#666666", "#e4e4e4", "#257de0", "#f47230", "#dc3c3d"
when = lambda s: dt.datetime.fromisoformat(s)
cash = lambda v, d=2: f"{'-' if v < 0 else '+'}${abs(v):,.{d}f}"
clock = lambda t: f"{t:%b} {t.day}, {t:%-I:%M %p}"

def luck(x, n=100000, seed=1):
    """If Kalshi's prices were exactly fair, how often would the same trades make this much or more? And what would they make on average?"""
    r = random.Random(seed); y = [(float(t["contracts"]), float(t["cost"])) for t in x]; real = sum(float(t["pnl"]) for t in x); hit = tot = 0
    for _ in range(n):
        p = sum(k * ((r.random() < c) - c - fee(c)) for k, c in y); tot += p; hit += p >= real - .01
    return hit / n, tot / n

def summary(x):
    if not x: return {}
    n = len(x); p, avg = luck(x); f = lambda k: sum(float(t[k]) for t in x)
    return dict(trades=n, won=sum(ledger.made(t) for t in x), win_rate=sum(ledger.made(t) for t in x) / n, needed=ledger.needed(x, sum(float(t["cost"]) + fee(float(t["cost"])) for t in x) / n),
                profit=round(f("pnl"), 2), staked=round(sum(float(t["contracts"]) * float(t["cost"]) + float(t["fee"]) for t in x), 2), fees=round(f("fee"), 2), luck=round(p, 3), if_fair=round(avg, 2), up=sum(t["side"] == "up" for t in x),
                up_won=sum(t["side"] == "up" and ledger.made(t) for t in x), best=max(float(t["pnl"]) for t in x), worst=min(float(t["pnl"]) for t in x))

def bitcoin(lo, hi):
    """Coinbase price every 5 minutes."""
    out = {}
    while lo < hi:
        for c in feeds._get("https://api.exchange.coinbase.com/products/BTC-USD/candles", granularity=300, start=int(lo), end=int(min(hi, lo + 280*300))): out[c[0] + 300] = float(c[4])
        lo += 280*300
    return sorted(out.items())

class Plot:
    """A small chart as SVG, so Obsidian shows it with no plugin."""
    def __init__(s, title, x, y, w=760, h=300, money=lambda v: cash(v, 0) if v else "$0"):
        s.w, s.h, s.x, s.y, s.l, s.r, s.t, s.b, s.o = w, h, x, y, 62, 20, 44, 34, []; s.title, s.money = title, money
        step = next(k for k in (1,2,5,10,20,50,100,200,500,1000,2000) if (y[1]-y[0])/k <= 6); v = -(-y[0]//step)*step
        while v <= y[1]: s.line(s.l, s.Y(v), w-s.r, s.Y(v), SOFT if v == 0 else GRID, 1); s.text(s.l-8, s.Y(v)+4, money(v), "end"); v += step
    X = lambda s, v: s.l + (v-s.x[0])/(s.x[1]-s.x[0])*(s.w-s.l-s.r)
    Y = lambda s, v: s.h-s.b-(v-s.y[0])/(s.y[1]-s.y[0])*(s.h-s.t-s.b)
    def line(s, a, b, c, d, col, w=2): s.o.append(f'<line x1="{a:.1f}" y1="{b:.1f}" x2="{c:.1f}" y2="{d:.1f}" stroke="{col}" stroke-width="{w}"/>')
    def text(s, x, y, t, a="start", col=SOFT, size=12, bold=""): s.o.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{a}" fill="{col}" font-size="{size}"{bold}>{t}</text>')
    def path(s, pts, col): s.o.append(f'<polyline fill="none" stroke="{col}" stroke-width="2" stroke-linejoin="round" points="{" ".join(f"{s.X(a):.1f},{s.Y(b):.1f}" for a, b in pts)}"/>')
    def dot(s, a, b, col, label=""): s.o.append(f'<circle cx="{s.X(a):.1f}" cy="{s.Y(b):.1f}" r="5" fill="{col}" stroke="#fff" stroke-width="2"><title>{label}</title></circle>')
    def tri(s, a, b, up, col, label=""):
        x, y, k = s.X(a), s.Y(b), 1 if up else -1; s.o.append(f'<path d="M{x-7:.1f},{y+6*k:.1f}L{x+7:.1f},{y+6*k:.1f}L{x:.1f},{y-7*k:.1f}Z" fill="{col}" stroke="#fff" stroke-width="1.5"><title>{label}</title></path>')
    def times(s):
        a, b = s.x; step = next(k for k in (3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800) if (b-a)/k <= 9); z = dt.datetime.fromtimestamp(a).astimezone().utcoffset().total_seconds(); v = -(-(a+z)//step)*step-z
        while v <= b: t = dt.datetime.fromtimestamp(v); s.text(s.X(v), s.h-s.b+20, f"{t:%b} {t.day}" if step >= 86400 or t.hour == 0 else f"{t:%-I %p}", "middle"); v += step
    def key(s, items):
        x = s.w-s.r
        for name, col, shape in reversed(items):
            x -= 7*len(name); s.text(x, 22, name); x -= 14; s.o.append(f'<path d="M{x},{22}L{x+10},{22}L{x+5},{13}Z" fill="{col}"/>' if shape == "up" else f'<path d="M{x},{13}L{x+10},{13}L{x+5},{22}Z" fill="{col}"/>' if shape == "down" else f'<rect x="{x}" y="12" width="10" height="10" rx="2" fill="{col}"/>'); x -= 14
    def save(s, name):
        PICS.mkdir(parents=True, exist_ok=True); s.text(14, 22, s.title, col=INK, size=14, bold=' font-weight="600"')
        (PICS/f"{name}.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s.w} {s.h}" width="{s.w}" height="{s.h}" font-family="-apple-system,Helvetica,Arial,sans-serif" role="img" aria-label="{s.title}"><rect width="100%" height="100%" rx="8" fill="#fff"/>{"".join(s.o)}</svg>')

def pad(v, f=.08): lo, hi = min(v), max(v); g = (hi-lo or 1)*f; return lo-g, hi+g

def real_trades():
    """The same kind of page for your own Kalshi trades: vault/Real trades.md. Needs an export in data/real."""
    L = real.fills()
    if not L: return
    O = real.orders(real.enrich(L)); past = OUT/"past_by_price.json"; past = json.loads(past.read_text()) if past.exists() else []; M, cum = {}, 0
    for o in O: M.setdefault(o["ticker"], []).append(o)
    rows = []
    for i, (tk, x) in enumerate(sorted(M.items(), key=lambda kv: kv[1][0]["opened"]), 1):
        f = lambda k: sum(o[k] for o in x); cum += f("pnl"); t = dt.datetime.fromtimestamp(x[0]["opened"])
        rows.append(dict(n=i, ticker=tk, t=dt.datetime.fromtimestamp(x[0]["opened"], dt.timezone.utc).isoformat(), time=clock(t), closes=f"{dt.datetime.fromtimestamp(real_close(tk)):%-I:%M %p}", side=" then ".join(k for k, _ in itertools.groupby(o["side"] for o in x)), orders=len(x), stake=round(f("stake"), 2),
                         price=round(f("stake")/f("n"), 3), gap=round(x[0]["gap"], 2), fees=round(f("fees"), 2), pnl=round(f("pnl"), 2), total=round(cum, 2)))
    P = []
    for b in past:
        x = [r for r in L if b["low"] < r["entry"] <= b["high"]]; st = sum(r["stake"] for r in x)
        P.append(dict(price="10¢ or less" if b["low"] == 0 else "Above 95¢" if b["high"] == 1 else f"{100*b['low']:.0f}–{100*b['high']:.0f}¢", stake=round(st, 2), pnl=round(sum(r["pnl"] for r in x), 2), yours=round(100*sum(r["pnl"] for r in x)/st, 1) if st else None, past=b["past"], past_n=b["past_n"]))
    r = random.Random(1); v = [m["pnl"] for m in rows]; sims = sorted(sum(r.choices(v, k=len(v))) for _ in range(20000)); f = lambda k: round(sum(o[k] for o in O), 2); top = max(rows, key=lambda m: m["total"])
    st = dict(markets=len(rows), won=sum(m["pnl"] > 0 for m in rows), orders=len(O), stake=f("stake"), fees=f("fees"), profit=f("pnl"), before_fees=round(sum(o["pnl"]+o["fees"] for o in O), 2), up=sum(o["side"] == "up" for o in O), low=round(sims[500]), high=round(sims[19500]), peak=top["total"], peak_time=top["closes"],
              usual=round(sum(p["stake"]*p["past"]/100 for p in P), 2), against=sum(o["toward"] < 0 for o in O), agree=sum(bool(o["bot"]) for o in O), cheap_stake=round(sum(p["stake"] for p in P[:2]), 2), cheap=round(sum(p["pnl"] for p in P[:2]), 2))
    for name, v in dict(real_markets=rows, real_prices=P, real_stats=[st]).items(): (OUT/f"{name}.json").write_text(json.dumps(v))
    p = Plot("Your real trades: running total", (0, len(rows)), pad([0]+[m["total"] for m in rows])); p.path([(0, 0)]+[(m["n"], m["total"]) for m in rows], SOFT)
    for m in rows: p.dot(m["n"], m["total"], BLUE if m["pnl"] > 0 else RED, f"{m['time']}: {cash(m['pnl'])}, total {cash(m['total'])}")
    p.text(p.l, p.h-12, "First market"); p.text(p.w-p.r, p.h-12, "Latest", "end"); p.key([("won", BLUE, ""), ("lost", RED, "")]); p.save("real-running")
    p = Plot("Your real trades: each market", (0, len(rows)), pad([0]+[m["pnl"] for m in rows], .12)); w = (p.w-p.l-p.r)/len(rows)*.7
    for i, m in enumerate(rows):
        y0, y1 = p.Y(0), p.Y(m["pnl"]); p.o.append(f'<rect x="{p.X(i+.5)-w/2:.1f}" y="{min(y0-1.5*(m["pnl"] >= 0), y1):.1f}" width="{w:.1f}" height="{max(1.5, abs(y1-y0)):.1f}" rx="2" fill="{BLUE if m["pnl"] > 0 else RED}"/>')
        if abs(m["pnl"]) > 30: p.text(p.X(i+.5), y1-6 if m["pnl"] > 0 else y1+14, m["closes"], "middle", INK, 11)
    p.text(p.l, p.h-12, "First market"); p.text(p.w-p.r, p.h-12, "Latest", "end"); p.key([("won", BLUE, ""), ("lost", RED, "")]); p.save("real-each")
    out = ["# Real trades", "", f"Sam's own trades on Kalshi, real money, from the export in `data/real`. {rows[0]['time']} to {rows[-1]['time']}, Denver time. The bot's pretend trades are on the [[Trade report]]. To refresh: put a newer export in `data/real` and run `uv run python -m bot report`.", "",
           f"**{len(rows)} markets, {st['won']} won, {cash(st['profit'])}.** That is {cash(st['before_fees'])} before ${st['fees']:.2f} in fees. Markets like these could have ended anywhere from {cash(st['low'], 0)} to {cash(st['high'], 0)} by luck, so the total says little either way.", "", "![[real-running.svg]]", "", "![[real-each.svg]]", "", "Labels show when the market closed.", "",
           "## By price paid", "", "Profit or loss as a share of the money staked, after fees. The last column is every price on offer over 181 days, not just Sam's.", "", "| Price paid | Staked | Profit | Your return | Past return |", "|---|---|---|---|---|"]
    out += [f"| {x['price']} | ${x['stake']:.0f} | {cash(x['pnl'])} | {format(x['yours'], '+.1f')+'%' if x['yours'] is not None else ''} | {x['past']:+.1f}% |" for x in P]
    notes = OUT/"real_notes.json"
    if notes.exists(): out += ["", "## What went well and what didn't", ""] + [f"- **{x['head']}** {x['text']}" for x in json.loads(notes.read_text())]
    out += ["", "## Every market", "", "| First buy | Closed | Side | Orders | Staked | Average price | BTC gap at first buy | Profit | Running total |", "|---|---|---|---|---|---|---|---|---|"] + [f"| {m['time']} | {m['closes']} | {m['side']} | {m['orders']} | ${m['stake']:.2f} | {100*m['price']:.1f}¢ | {cash(m['gap'], 0)} | {cash(m['pnl'])} | {cash(m['total'])} |" for m in rows[::-1]]
    (ROOT/"vault"/"Real trades.md").write_text("\n".join(out)+"\n"); print(f"Your real trades: {len(rows)} markets, {cash(st['profit'])}. Saved to vault/Real trades.md"); return st

def real_close(ticker): return json.loads(real.KNOWN.read_text())[ticker][1]

def run():
    real_trades()
    T = [t for t in ledger.read() if t["result"]]; L = [r for r in ledger.read(limit.CSV) if r["result"]]
    if not T: print("No finished pretend trades yet."); return
    a, b = min(when(t["entered"]) for t in T).timestamp()-1800, dt.datetime.now().timestamp(); btc = bitcoin(a, b); sm = {k: summary([t for t in T if k in ("all", t["rule"])]) for k in ("all", "main", "late")}; s = sm["all"]
    rows, run_ = [], 0
    for i, t in enumerate(T, 1): run_ += float(t["pnl"]); rows.append(dict(n=i, ticker=t["ticker"], entered=t["entered"], time=clock(when(t["entered"])), rule=t["rule"], side=t["side"], gap=float(t["gap"]), minutes_left=float(t["minutes_left"]), cost=float(t["cost"]), multiplier=float(t["multiplier"]), result=t["result"], pnl=float(t["pnl"]), total=round(run_, 2)))
    lim, x, y = [], 0, 0
    for i, r in enumerate(L, 1): x += float(r["now_pnl"]); y += float(r["limit_pnl"]); lim.append(dict(n=i, ticker=r["ticker"], signal_at=r["signal_at"], time=clock(when(r["signal_at"])), rule=r["rule"], side=r["side"], filled="yes" if float(r["filled"]) > 0 else "no", result=r["result"], now=float(r["now_pnl"]), limit=float(r["limit_pnl"]), now_total=round(x, 2), limit_total=round(y, 2)))
    stats = dict(as_of=dt.datetime.now().astimezone().isoformat(timespec="seconds"), **s, down=s["trades"]-s["up"], down_won=s["won"]-s["up_won"], btc_first=float(T[0]["robinhood"]), btc_change=round(btc[-1][1]-min(btc, key=lambda c: abs(c[0]-when(T[0]["entered"]).timestamp()))[1], 2),
                 limit_signals=len(L), limit_filled=sum(r["filled"] == "yes" for r in lim), limit_profit=round(y, 2), now_profit=round(x, 2))
    OUT.mkdir(parents=True, exist_ok=True)
    for name, v in dict(trades=rows, limit=lim, btc=[dict(t=dt.datetime.fromtimestamp(c, dt.timezone.utc).isoformat(), price=p) for c, p in btc], stats=[stats], rules=[dict(rule=k, **v) for k, v in sm.items() if v]).items(): (OUT/f"{name}.json").write_text(json.dumps(v))
    ts = [when(r["entered"]).timestamp() for r in rows]; col = lambda r: BLUE if r["rule"] == "main" else ORANGE; keys = [("main rule", BLUE, ""), ("late rule", ORANGE, "")]
    tip = lambda r: f"{r['time']}: {r['rule']} rule, {r['side']}, {r['result']} {cash(r['pnl'])}"
    p = Plot("Running profit, pretend money", (a, b), pad([0]+[r["total"] for r in rows])); pts = [(a, 0)]
    for r, t in zip(rows, ts): pts += [(t, pts[-1][1]), (t, r["total"])]
    p.path(pts+[(b, rows[-1]["total"])], SOFT); [p.dot(t, r["total"], col(r), tip(r)) for r, t in zip(rows, ts)]; p.times(); p.key(keys); p.save("running-profit")
    p = Plot("Profit or loss on each trade", (0, len(rows)), pad([0]+[r["pnl"] for r in rows], .12)); w = min(34, (p.w-p.l-p.r)/len(rows)*.7)
    for i, r in enumerate(rows):
        x0, y0, y1 = p.X(i+.5), p.Y(0), p.Y(r["pnl"]); p.o.append(f'<rect x="{x0-w/2:.1f}" y="{min(y0-1.5*(r['pnl'] >= 0),y1):.1f}" width="{w:.1f}" height="{max(1.5,abs(y1-y0)):.1f}" rx="2" fill="{col(r)}"><title>{tip(r)}</title></rect>')
        if len(rows) <= 24: p.text(x0, y1-6 if r["pnl"] >= 0 else y1+14, f"{r['pnl']:+.2f}", "middle", INK, 11)
    p.text(p.l, p.h-12, "First trade"); p.text(p.w-p.r, p.h-12, "Latest", "end"); p.key(keys); p.save("each-trade")
    p = Plot("BTC price, and where the bot bought", (a, b), pad([c for _, c in btc]), money="${:,.0f}".format); p.path(btc, SOFT)
    for r, t in zip(rows, ts): p.tri(t, min(btc, key=lambda c: abs(c[0]-t))[1], r["side"] == "up", RED if r["result"] == "lost" else BLUE, tip(r))
    p.times(); p.key([("bought Up", BLUE, "up"), ("bought Down", BLUE, "down"), ("lost", RED, "")]); p.save("btc-and-trades")
    if len(lim) > 1:
        p = Plot("Buying at once against a limit order, same signals", (0, len(lim)), pad([0]+[r[k] for r in lim for k in ("now_total", "limit_total")]))
        for k, c in (("now_total", BLUE), ("limit_total", ORANGE)): p.path([(0, 0)]+[(r["n"], r[k]) for r in lim], c)
        p.text(p.l, p.h-12, "First signal"); p.text(p.w-p.r, p.h-12, "Latest", "end"); p.key([("buy at once", BLUE, ""), ("limit order", ORANGE, "")]); p.save("limit-orders")
    m = cash
    out = ["# Trade report", "", f"Pretend money, up to {clock(dt.datetime.now())}. To refresh it: `uv run python -m bot report`. The [[Scoreboard]] refreshes by itself.", "",
           f"**{s['trades']} trades, {s['won']} won, {m(s['profit'])}.** If Kalshi's prices were exactly fair, the same trades would do this well about {s['luck']:.0%} of the time and make {m(s['if_fair'])} on average.", "",
           "| Rule | Trades | Won | Needed to break even | Profit |", "|---|---|---|---|---|"] + [f"| {n} | {v['trades']} | {v['win_rate']:.1%} | {v['needed']:.1%} | {m(v['profit'])} |" for n, v in (("Both", sm["all"]), ("Main", sm["main"]), ("Late", sm["late"])) if v] + [
           "", "![[running-profit.svg]]", "", "![[each-trade.svg]]", "", f"{stats['up']} of the {s['trades']} trades bought Up, and BTC has moved {cash(stats['btc_change'], 0)} since the first trade.", "", "![[btc-and-trades.svg]]", ""]
    if len(lim) > 1: out += ["## Limit orders", "", f"{len(L)} signals, {stats['limit_filled']} limit orders filled. Limit orders made {m(stats['limit_profit'])}, buying at once {m(stats['now_profit'])}. See [[Limit order test]].", "", "![[limit-orders.svg]]", ""]
    out += ["## Every trade", "", "| Time | Rule | Side | Gap | Minutes left | Price | Result | Profit | Running total |", "|---|---|---|---|---|---|---|---|---|"]
    out += [f"| [[{r['ticker']}\\|{r['time']}]] | {r['rule']} | {r['side']} | {cash(r['gap'], 0)} | {r['minutes_left']:.1f} | {100*r['cost']:.1f}¢ | {r['result']} | {m(r['pnl'])} | {m(r['total'])} |" for r in rows[::-1]]
    (ROOT/"vault"/"Trade report.md").write_text("\n".join(out)+"\n"); print(f"{s['trades']} trades, {m(s['profit'])}. Saved to vault/Trade report.md"); return stats

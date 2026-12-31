"""The evidence check: compares each bot's settings with other settings on every new market, and changes a bot only when there's enough proof. Places no orders.

What counts as proof was fixed on 30 Dec 2026, before any result was in, and tried on the past year (study/coach_test.py). Decisions are made once a month, because deciding every day would find luck.
- The Chance bot learns again from the past six months, every month. On past markets its model went stale without that.
- The sliders of the Chance bot, the Dip bot and Late at 98¢ move by themselves when another setting has the proof.
- The Main bot, and any bot that real bets are following, is never changed here. It only gets a suggestion, and the owner decides.
Every other bot is locked or is there to be compared, so it stays the same. Changes, suggestions and "no change" all go into data/changes.csv."""
import csv, copy, datetime as dt, json, math, threading, time, numpy as np, pandas as pd
from . import chance, dip, eager, ledger, real_money, side
from .strategy import ROOT, fee, load_config
LOG, STATE, PAGE, PAST, BASE = ROOT/"data"/"changes.csv", ROOT/"data"/"coach.json", ROOT/"vault"/"Bot updates.md", ROOT/"bot"/"coach_past.json", ROOT/"bot"/"chance_past.npz"
COLS = ["at", "bot", "kind", "what", "why"]      # kind: changed, idea or same
DAYS, BETS, NEW, ALL, MAIN, HANDS_OFF, MARKETS = 30, 100, 1., 2., 3., 30, 24      # MARKETS: a day with fewer than this doesn't count, because the Mac was mostly asleep
MOVES, NAMES = ("chance", "dip", "late98"), dict(main="Main bot", chance="Chance bot", dip="Dip bot", late98="Late at 98¢ or less")
IDEAS = {"early 10 to 8": ("Early rule with 10 to 8 minutes left", "main_rule", dict(max_minutes_left=10)), "early 11 to 5": ("Early rule with 11 to 5 minutes left", "main_rule", dict(min_minutes_left=5)), "late from 6": ("Late rule from 6 minutes left", "late_rule", dict(max_minutes_left=6)),
         "late at 98": ("Late rule only at 98¢ or less", "late_rule", dict(most=.98)), "no late": ("No late rule", "late_rule", dict(enabled=False))}
_lock, _now = threading.Lock(), {}

# ---- what each setting would have done

def fresh(path=None):
    """Every new market minute by minute, from the AI log: written down before the result was known."""
    r = ledger.read(path or ROOT/"data"/"ai_log.csv"); d = pd.DataFrame(r)
    if d.empty: return d
    for k in ("minutes_left", "gap", "zz", "up_cost", "down_cost"): d[k] = pd.to_numeric(d[k], errors="coerce")
    d["exact"] = d.minutes_left; d["left"] = np.ceil(d.minutes_left).astype(int); d["day"] = d["at"].str[:10]; d["yes"] = d.result == "yes"; d["move"] = (d.gap/d.zz).abs()/np.sqrt(np.maximum(d.exact-1+1/3, 1/3))
    d["kalshi"] = pd.to_numeric(d.kalshi, errors="coerce"); d = tidy(d); W = models(); use = [next((w for since, w in W if since <= x), W[-1][1]) for x in d.day]      # the model it had that day, on the price of that same second
    d["chance"] = [chance.chance(g/(m*math.sqrt(e)), e, k, w) for g, m, e, k, w in zip(d.gap, d.move, d.exact, d.kalshi, use)]; return d

def models():
    """[(first day in use, weights)], the newest first."""
    try: h = [(str(a), list(w)) for a, w in json.loads(chance.LEARNED.read_text())["history"]]
    except (OSError, ValueError, KeyError, TypeError): h = []
    return h[::-1]+[("", json.loads(chance.MODEL.read_text())["weights"])]

def tidy(d):
    d = d[(d.up_cost > 0) & (d.down_cost > 0) & (d.up_cost < 1) & (d.down_cost < 1) & (d.up_cost+d.down_cost-1 <= .0301) & np.isfinite(d.move) & (d.gap != 0)].copy(); d["up"] = d.gap > 0; d["cost"] = np.where(d.up, d.up_cost, d.down_cost)
    return d.sort_values(["ticker", "left"], ascending=[True, False], kind="stable").reset_index(drop=True)

def rule(d, r, late=False):
    x = 1/d.cost; ok = (x <= r["max_multiplier"]) & (d.cost <= r.get("most", 1)) if late else x > r["min_multiplier"]
    return ok & bool(r["enabled"]) & (d.left >= r["min_minutes_left"]) & (d.left <= r["max_minutes_left"]) & (d.gap.abs() >= np.maximum(r["min_gap_dollars"], r["min_gap_moves"]*d.move*np.sqrt(d.exact)))

def play(bot, d, cfg, how):
    """The bets one setting would have made. how is a slider level, or the name of one of the IDEAS for the Main bot. -> day, dollars at $10 a bet, and the same with prices 1¢ worse"""
    level = eager.NORMAL if how in IDEAS else how; side_up = d.up
    if bot == "chance":
        o = eager.edge(chance.settings(cfg), level); p = np.where(d.up, d.chance, 1-d.chance); x = d[(p-d.cost-fee(d.cost) >= o["min_edge_cents"]/100) & (100*d.cost > o["min_price_cents"])]
    else:
        c = eager.rules(side.LATE_ONLY if bot == "late98" else cfg, bot, level)
        if how in IDEAS: _, part, new = IDEAS[how]; c[part].update(new)
        if bot == "late98": c["late_rule"]["most"] = .98
        if bot == "dip": c["late_rule"]["enabled"] = False
        x = d[rule(d, c["main_rule"]) | rule(d, c["late_rule"], True)]
    x = x.drop_duplicates("ticker")
    if bot == "dip":
        o = dip.settings(cfg); y = d.merge(x[["ticker", "left", "up", "cost"]].rename(columns=dict(left="left0", up="side", cost="cost0")), on="ticker"); y["cost"] = np.where(y.side, y.up_cost, y.down_cost); ahead = y.gap*np.where(y.side, 1, -1)/(y.move*np.sqrt(y.exact))
        x = y[(y.left < y.left0) & (y.left > dip.LAST) & (100*(y.cost0-y.cost) >= o["min_drop_cents"]-1e-6) & (ahead >= o["still_ahead_moves"])].drop_duplicates("ticker").assign(up=lambda z: z.side)
    won = x.up == x.yes; usd = lambda c: 10/c*(won-c-fee(c)); worse = np.minimum(x.cost+.01, .999); return pd.DataFrame(dict(day=x.day, usd=usd(x.cost), worse=usd(worse)))

def options(bot, level): return {n: k for k, n in enumerate(eager.NAMES)} | ({k: k for k in IDEAS} if bot == "main" else {})
def called(how): return IDEAS[how][0] if how in IDEAS else f"Slider at {how}"

def daily(b, days): g = b.groupby("day")[["usd", "worse"]].sum().reindex(days, fill_value=0.); return np.round(g.values, 3)

def table(bot, d, cfg, days=None):
    """{setting: [[dollars, dollars with worse prices] for each day]} and how many bets each made."""
    n = d.groupby("day").ticker.nunique() if len(d) else pd.Series(dtype=int); days = list(n[n >= MARKETS].index) if days is None else days
    got = {k: play(bot, d[d.day.isin(days)], cfg, h) for k, h in options(bot, None).items()} if days else {}; return dict(days=days, bets={k: len(v) for k, v in got.items()}, usd={k: daily(v, days) for k, v in got.items()})

# ---- is it enough proof?

def sure(x): s = x.std(ddof=1)/math.sqrt(len(x)) if len(x) > 1 else 0; return float(x.mean()/s) if s > 1e-9 else 0.

def weigh(bot, new, old, now, how):
    """One other setting against the one in use, on new markets and on all of them. new and old are tables; old can be None."""
    x = (new["usd"][how]-new["usd"][now]) if new["days"] else np.zeros((0, 2)); y = np.array(old["usd"][how])-np.array(old["usd"][now]) if old else np.zeros((0, 2)); both = np.concatenate([y, x]); n, bets = len(x), new["bets"].get(how, 0)
    a, b = sure(x[:, 0]), sure(both[:, 0]); good = b >= (MAIN if bot == "main" else ALL) and a >= NEW and both[:, 1].mean() > 0; enough = n >= DAYS and bets >= BETS
    return dict(how=how, days=n, bets=bets, new=float(x[:, 0].mean()) if n else 0., past=float(y[:, 0].mean()) if len(y) else None, sure_new=round(a, 2), sure_all=round(b, 2), ok=bool(enough and good), enough=enough)

def compare(bot, new, old, now):
    """Every other setting, the strongest first."""
    return sorted((weigh(bot, new, old, now, k) for k in new["usd"] if k != now), key=lambda r: (-r["ok"], -r["sure_all"])) if new["days"] else []

def past(cfg):
    """How every setting did on the past year. Only counts while the rules it was measured with are still the ones in use."""
    try: p = json.loads(PAST.read_text())
    except (OSError, ValueError): return {}
    same = [cfg["main_rule"], cfg["late_rule"]] == p["with"]["rules"]; ok = dict(main=same, dip=same and {k: v for k, v in dip.settings(cfg).items() if k != "enabled"} == p["with"]["dip"], chance=chance.settings(cfg)["min_edge_cents"] == p["with"]["edge"], late98=True)
    return {k: v for k, v in p["bots"].items() if ok[k]}

# ---- the Chance bot learns again

def teach(z, left, mid, y, hold=20.):
    """The same way of learning that was tested: start from Kalshi's own price and stray only as far as the results ask for."""
    z = np.clip(z, -6, 6); t = left/10; p = np.clip(mid, .004, .996); q = np.log(p/(1-p)); A = np.column_stack([np.ones(len(z)), z, z*t, z*np.abs(z)/3, q, q*t, q*np.abs(q)/5]); w = np.zeros(7); w[4] = 1; w0 = w.copy(); H = hold*np.eye(7)
    for _ in range(12): p = 1/(1+np.exp(-np.clip(A@w, -30, 30))); w = w+np.linalg.solve(A.T@(A*(p*(1-p))[:, None])+H, A.T@(y-p)-H@(w-w0))
    return w

def relearn(today, months=6, least=3000):
    """Teaches the Chance bot from the six months before this one. None if there are too few markets to learn from."""
    end = dt.datetime(today.year, today.month, 1).astimezone().timestamp(); k = today.year*12+today.month-1-months; begin = dt.datetime(k//12, k % 12+1, 1).astimezone().timestamp()
    b = np.load(BASE); old = {k: b[k] for k in ("ts", "z", "left", "mid", "yes")}; new = [r for r in ledger.read(chance.LOOKS) if dt.datetime.fromisoformat(r["at"]).timestamp() > old["ts"].max()]
    add = dict(ts=[dt.datetime.fromisoformat(r["at"]).timestamp() for r in new], z=[float(r["normal_moves"]) for r in new], left=[math.ceil(float(r["minutes_left"])) for r in new], mid=[float(r["kalshi"]) for r in new], yes=[r["result"] == "yes" for r in new])
    x = {k: np.concatenate([old[k], np.array(add[k], float)]).astype(float) for k in old}; ok = (x["ts"] > begin) & (x["ts"] <= end); n = len(np.unique((x["ts"][ok]-1)//900))
    if n < least: return None
    w = teach(*(x[k][ok] for k in ("z", "left", "mid", "yes")))
    return dict(weights=[round(float(v), 6) for v in w], markets=n, new=len({r["ticker"] for r in new if dt.datetime.fromisoformat(r["at"]).timestamp() <= end}), until=f"{dt.date(today.year, today.month, 1)-dt.timedelta(1)}") if np.isfinite(w).all() else None

# ---- the check itself

def state():
    try: s = json.loads(STATE.read_text()); return s if isinstance(s, dict) else {}
    except (OSError, ValueError): return {}

def put(path, j): path.parent.mkdir(exist_ok=True); tmp = path.with_suffix(".tmp"); tmp.write_text(json.dumps(j)); tmp.replace(path)

def note(bot, kind, what, why):
    new = not LOG.exists(); LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a", newline="") as f:
        w = csv.DictWriter(f, COLS)
        if new: w.writeheader()
        w.writerow(dict(at=dt.datetime.now().astimezone().isoformat(timespec="seconds"), bot=bot, kind=kind, what=what, why=why))
    print(f"  evidence check: {NAMES.get(bot, 'all bots')}: {what}", flush=True)

def real(bot): return real_money.is_on() and real_money.following() == bot      # real bets are copying it right now

def verdict(bot, r):
    if not r: return "No new days yet"
    if not r["enough"]: return f"Too early: {r['days']} of {DAYS} days, {r['bets']} of {BETS} bets"
    return ("Enough proof" if r["ok"] else "Ahead, but it could be luck" if r["new"] > 0 and r["sure_all"] > 0 else "Not better")

def review(today=None):
    """Once a day it compares. In a new month it also decides."""
    today = today or dt.date.today(); month = f"{today:%Y-%m}"; cfg = load_config(); s = state(); s.setdefault("decided", month); s.setdefault("seen", {}); d = fresh(); old = past(cfg); levels = eager.levels(); out, moved_any = [], False; decide = s["decided"] != month
    if decide:
        w = None if real("chance") else relearn(today)
        if w: put(chance.LEARNED, dict(w, history=[*models()[-2::-1], (str(today), w["weights"])])); note("chance", "changed", f"Learned again from {w['markets']:,} markets up to {dt.date.fromisoformat(w['until']):%b %-d}, {w['new']:,} of them new", "Its monthly refresh. On past markets a model that wasn't refreshed got worse and lost money")
    for bot in ("main",)+MOVES:
        now = eager.NAMES[levels[bot]]; was = s["seen"].get(bot)
        if was and was[0] != now: s["seen"][bot] = [now, str(today)]      # the owner moved it, so it's theirs for a while
        elif not was: s["seen"][bot] = [now, ""]
        moved = s["seen"][bot][1]; free = not moved or (today-dt.date.fromisoformat(moved)).days >= HANDS_OFF
        rows = compare(bot, table(bot, d, cfg) if len(d) else dict(days=[], bets={}, usd={}), old.get(bot), now); best = rows[0] if rows else None; text = verdict(bot, best)
        if best and best["ok"]:
            why = f"On {best['days']} new days and {best['bets']} bets it did ${best['new']:.2f} a day better than {now}, and it's still ahead with the past year counted in and prices 1¢ worse"; what = called(best["how"])
            if bot == "main" or real(bot): text = "Suggested to you" ; decide and note(bot, "idea", what, why)
            elif not free: text = f"You moved this slider on {dt.date.fromisoformat(moved):%b %-d}, so it stays put for {HANDS_OFF} days"
            elif decide: eager.save(bot, eager.NAMES.index(best["how"])); s["seen"][bot] = [best["how"], ""]; note(bot, "changed", f"Slider moved from {now} to {best['how']}", why); now, text, moved_any = best["how"], "Changed", True
            else: text = "Enough proof. It changes at the start of next month if that still holds"
        out.append(dict(bot=bot, name=NAMES[bot], now=now, best=called(best["how"]) if best else "", days=best["days"] if best else 0, bets=best["bets"] if best else 0, new=round(best["new"], 2) if best else None, past=round(best["past"], 2) if best and best["past"] is not None else None, verdict=text))
    if decide and not moved_any: note("all", "same", "No slider was moved", "Nothing had enough proof")
    s["decided"] = month; put(STATE, s); nxt = dt.date(today.year+today.month//12, today.month % 12+1, 1)
    with _lock: _now.clear(); _now.update(at=time.time(), next=str(nxt), days=DAYS, bets=BETS, rows=out)
    page(); return out

def known():
    """For the page."""
    with _lock: x = dict(_now)
    return dict(x, log=[dict(r, name=NAMES.get(r["bot"], "All bots")) for r in ledger.read(LOG)[::-1][:30]]) if x else None

def page():
    x = known(); cash = lambda v: "" if v is None else f"{'-' if v < 0 else '+'}${abs(v):.2f}"
    out = ["# Bot updates", "", f"What the bots learned from new markets, and what changed because of it. Last check: {dt.datetime.now():%b %-d, %-I:%M %p}. Next decisions: {dt.date.fromisoformat(x['next']):%b %-d}.", "", "## Changes", "", "| When | Bot | What | Why |", "|---|---|---|---|"]
    out += [f"| {r['at'][:16].replace('T', ' ')} | {r['name']} | {'Suggested: ' if r['kind'] == 'idea' else ''}{r['what']} | {r['why']} |" for r in x["log"]] or ["| | | Nothing yet | |"]
    out += ["", "## Where each bot stands", "", "The strongest other setting for each bot. Dollars a day are at $10 a bet, compared with the setting in use. New markets come from the AI log, looked at once a minute, so they're close to the bot's own bets but not the same.", "", "| Bot | Now | Strongest other setting | New markets, a day | Past year, a day | Verdict |", "|---|---|---|---|---|---|"]
    out += [f"| {r['name']} | {r['now']} | {r['best']} | {cash(r['new'])} | {cash(r['past'])} | {r['verdict']} |" for r in x["rows"]]
    out += ["", "## The rules for a change", "", "Fixed on 30 Dec 2026, before any result was in.", "", f"- **Once a month**, on the 1st. At least {DAYS} new days and {BETS} bets.", f"- The other setting has to be ahead on new markets, ahead on new and past markets together by more than luck usually explains, and still ahead when every price is 1¢ worse.",
            "- **Chance bot, Dip bot and Late at 98¢:** the slider moves by itself. If you move one of these sliders yourself, it's left alone for 30 days.", "- **Chance bot:** also learns again from the past six months, every month.", "- **Main bot, and any bot your real bets follow:** never changed here. It needs stronger proof, and then it's only a suggestion.",
            "- **All other bots** stay the same. They're locked tests, or they're there to be compared with the Main bot.", "", "How this was tested: `study/coach_test.py`."]
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def on(cfg): return bool((cfg.get("evidence_check") or {}).get("enabled"))

def run(stop=None):
    done = None
    while not (stop and stop.is_set()):
        try:
            if on(load_config()):
                if done != dt.date.today(): review(); done = dt.date.today()
            else: done = None; _now.clear()
        except Exception as e: print(f"  evidence check: {type(e).__name__}: {e}", flush=True); time.sleep(600)
        time.sleep(60)

def start(): threading.Thread(target=run, daemon=True).start()

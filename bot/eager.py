"""How eager each bot is to buy: the sliders on the page at http://localhost:8777. A bot follows a change at its next look, within seconds.

Normal is the bot's own rules. The other settings change one thing: how much of its usual gap (or edge, for the chance bot) it needs before it buys.
Time windows, price limits, stakes and loss limits stay the same. Every bet remembers the setting it was made at, so results never get mixed up."""
import copy, json, threading
from .strategy import ROOT
FILE, PAST = ROOT/"data"/"eagerness.json", ROOT/"bot"/"eager_past.json"
NAMES, SHARE, NORMAL = ["Very careful", "Careful", "Normal", "Eager", "Very eager"], [1.5, 1.25, 1, .75, .5], 2
BOTS, _lock = ("main", "chance", "coinbase", "late98", "limit", "dip", "middle"), threading.Lock()

def levels():
    """{bot: 0 to 4}. Anything missing or unreadable counts as Normal."""
    try: x = dict(json.loads(FILE.read_text()))
    except (OSError, ValueError, TypeError): x = {}
    return {k: x[k] if type(x.get(k)) is int and 0 <= x[k] < len(NAMES) else NORMAL for k in BOTS}

def save(bot, level):
    if bot not in BOTS+("all",) or type(level) is not int or not 0 <= level < len(NAMES): raise ValueError("no such bot or setting")
    with _lock:
        x = levels(); x.update({k: level for k in (BOTS if bot == "all" else (bot,))})
        FILE.parent.mkdir(exist_ok=True); tmp = FILE.with_suffix(".tmp"); tmp.write_text(json.dumps(x)); tmp.replace(FILE)
    return x

def name(bot): return NAMES[levels().get(bot, NORMAL)]

def rules(cfg, bot, level=None):
    """The bot's rules with its gaps made bigger or smaller, at its slider unless another level is given."""
    c, share = copy.deepcopy(cfg), SHARE[levels().get(bot, NORMAL) if level is None else level]
    for r in (c["main_rule"], c["late_rule"]):
        for k in ("min_gap_dollars", "min_gap_moves"): r[k] = round(r.get(k, 0)*share, 4)
    return c

def edge(o, level=None):
    """The chance bot's settings, with the edge it needs made bigger or smaller."""
    return {**o, "min_edge_cents": round(o["min_edge_cents"]*SHARE[levels()["chance"] if level is None else level], 3)}

def at(row): return row.get("eager") or NAMES[NORMAL]

def choices(bot, cfg):
    """What each setting means and how it did on past markets, for the page."""
    p = json.loads(PAST.read_text()); past = p.get(bot); o = (cfg.get("chance_bot") or {}).get("min_edge_cents", 2); out = []
    same = o == p["measured_with"]["edge"] if bot == "chance" else bot != "main" or [cfg["main_rule"], cfg["late_rule"]] == p["measured_with"]["rules"]      # your own rules may have changed since
    if bot == "dip": same = cfg["main_rule"] == p["measured_with"]["rules"][0] and {k: v for k, v in (cfg.get("dip_bot") or {}).items() if k != "enabled"} == p["measured_with"]["dip"]
    for i, share in enumerate(SHARE):
        does = f"Buys when its edge is {o*share:g}¢ or more" if bot == "chance" else "Needs its usual gap" if share == 1 else f"Needs {share:.0%} of its usual gap"
        if not past: out.append(dict(name=NAMES[i], does=does, past="No past result: nobody recorded all seven exchanges' prices together, so only new bets can test it.")); continue
        r = past[i]; bets = f"about {r['per_day']:.0f} bets a day" if r["per_day"] >= 1.5 else "about 1 bet a day" if r["per_day"] >= .8 else f"about 1 bet every {1/r['per_day']:.0f} days"
        if not same: did = "Your rules have changed since this was measured, so there's no past result to show."
        elif "cents" not in r: did = f"On past markets: {bets}. How many offers would have filled can't be known."
        else:
            c = r["cents"]; made = f"{'made' if c > 0 else 'lost'} {abs(c):.1f}¢ a contract after fees"
            luck = f"It never lost in those {r['n']} bets, which won't last" if r["won"] == 1 else "More than luck usually explains" if r["lo"] > 0 or r["hi"] < 0 else "Could be luck either way"
            did = f"On past markets: {bets}, {made}. {luck}."
        out.append(dict(name=NAMES[i], does=does, past=did))
    return out

def table(rows, pnl="pnl"):
    """Results split by setting, for the Obsidian pages. Empty while every bet was made at Normal."""
    done = [r for r in rows if r["result"]]
    if all(at(r) == NAMES[NORMAL] for r in done): return []
    out = ["", "## By how eager it was", "", "| Setting | Finished bets | Won | Profit |", "|---|---|---|---|"]
    for n in NAMES:
        x = [r for r in done if at(r) == n]; total = sum(float(r[pnl]) for r in x)
        if x: out.append(f"| {n} | {len(x)} | {sum('won' in (r['result'], r.get('would')) for r in x)/len(x):.0%} | {'-' if total < 0 else '+'}${abs(total):,.2f} |")
    return out

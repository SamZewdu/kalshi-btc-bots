"""New rules tried on pretend money next to your own. Each test is counted by itself. Places no orders, and never touches your settings, your trades or the Scoreboard.

All tests look at the same moment, so they can be compared. The rules are frozen here on purpose: changing config.yaml doesn't mix two different tests together. Only the eagerness slider changes them, and each bet remembers its setting."""
import copy, csv, datetime as dt, threading, time
from . import eager, feeds, ledger, real_money
from .strategy import ROOT, load_config, decide, fee, needed, stopped
CSV, PAGE = ROOT/"data"/"rule_tests.csv", ROOT/"vault"/"Rule tests.md"
COLS = ["test","ticker","entered","rule","side","btc","target","gap","minutes_left","contracts","cost","multiplier","fee","result","settled_at","pnl","eager","need"]
STAKE, SPREAD, MAX_AGE = 10, .03, 5
RULES = dict(main_rule=dict(enabled=True, min_minutes_left=8, max_minutes_left=11, min_multiplier=1.2, min_gap_dollars=0, min_gap_moves=1),
             late_rule=dict(enabled=False, min_minutes_left=1, max_minutes_left=5, max_multiplier=1.2, min_gap_dollars=300, min_gap_moves=1), price=dict(robinhood_offset=0))      # the late rule is off since 1 Jan 2027: it bet under 1.2x, risking a lot to win a little
LATE_ONLY = copy.deepcopy(RULES); LATE_ONLY["main_rule"]["enabled"] = False; LATE_ONLY["late_rule"]["enabled"] = True      # the 98 cent test, shut down
# name: (title, what it does, whose BTC price, rules, most it may pay per contract, its switch in config.yaml)
TESTS = {"today": ("Your rules on 27 Dec", "The main rule as you had it, with Robinhood's price, and the late rule until 1 Jan 2027. This is the yardstick for the others.", "robinhood", RULES, 1, None),
         "coinbase": ("Coinbase's price", "The same rules, with Coinbase's price in place of Robinhood's.", "coinbase", RULES, 1, "coinbase_price"),
         "late98": ("Late trades at 98¢ or less", "Only the late rule, with Robinhood's price, and only when the contract costs 98¢ or less.", "robinhood", LATE_ONLY, .98, "late_price_limit"),
         "middle": ("Middle price", "The same rules, with the middle price of the seven exchanges behind Kalshi's price in place of Robinhood's. Started on 28 Dec 2026, later than the others.", "middle", RULES, 1, "middle_price")}

def switched_on(cfg):
    o = cfg.get("rule_tests") or {}
    x = [k for k, t in TESTS.items() if t[5] and o.get(t[5])] if o.get("enabled") else []
    return ["today"] + x if x else []

def pick(test, prices, target, left, up, down, move):
    """The entry decision for one test. up and down are (contracts, average cost)."""
    _, _, source, rules, most, _ = TESTS[test]; btc = prices.get(source)
    if btc is None: return None
    rules = eager.rules(rules, test); side, rule, why = decide(rules, btc, target, left, up[1], down[1], move)
    if not side: return None
    n, c = up if side == "up" else down
    if c > most + 1e-9: return None
    return dict(test=test, rule=rule, side=side, btc=round(btc, 2), target=target, gap=round(btc - target, 2), minutes_left=round(left, 2), contracts=n, cost=round(c, 4), multiplier=round(1/c, 3), fee=round(n * fee(c), 4), result="", settled_at="", pnl="", eager=eager.name(test), need=round(needed(rules[rule+"_rule"], move, left), 2))

def look(mk, tests):
    """One look at the live market for every test that hasn't traded it yet."""
    from .paper import fill
    prices = {}
    for name in {TESTS[t][2] for t in tests}:
        p, at = getattr(feeds, name)()
        if time.time() - at <= MAX_AGE: prices[name] = p
    b = feeds.book(mk["ticker"]); left = (mk["close_ts"] - time.time()) / 60
    if not b["up"] or not b["down"] or b["up"][0][0] + b["down"][0][0] - 1 > SPREAD + 1e-9: return []
    up, down = fill(b["up"], STAKE), fill(b["down"], STAKE); now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    return [dict(ticker=mk["ticker"], entered=now, **r) for r in (pick(t, prices, mk["target"], left, up, down, mk.get("move")) for t in tests) if r]

def save(rows):
    tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV); page(rows)

def settle(rows):
    changed = False; known = {}
    for r in rows:
        if r["result"]: continue
        if r["ticker"] not in known: known[r["ticker"]] = feeds.result(r["ticker"])
        res, val = known[r["ticker"]]
        if res in ("yes", "no"): ledger.settle(r, res); r["settled_at"] = val; changed = True
    if changed: save(rows)

def page(rows):
    cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"; out = ["# Rule tests", "", f"Pretend money, separate from the [[Scoreboard]] and from each other. $10 a trade, one trade per market. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "",
        "Ideas running next to your current rules. To switch one off, set it to `false` under `rule_tests` in `config.yaml`.", "", "| Test | Finished trades | Won | Needed to break even | Per contract | Profit |", "|---|---|---|---|---|---|"]
    for k, t in TESTS.items():
        x = [r for r in rows if r["test"] == k and r["result"] and eager.at(r) == "Normal"]; n = len(x); f = lambda c: sum(float(r[c]) for r in x)
        out.append(f"| {t[0]} | {n} | " + (f"{sum(r['result'] == 'won' for r in x)/n:.1%} | {sum(float(r['cost'])+fee(float(r['cost'])) for r in x)/n:.1%} | {100*f('pnl')/f('contracts'):+.1f} cents | {cash(f('pnl'))} |" if n else "| | | |"))
    out += ["", "Don't read much into this before a few hundred trades. The 98¢ test was shut down on 1 Jan 2027, because it risked a lot to win a little. Its past trades stay here. The other tests stopped making late trades, under 1.2x, on the same day.", ""] + [f"- **{t[0]}:** {t[1]}" for t in TESTS.values()]
    left_out = sum(1 for r in rows if r["result"] and eager.at(r) != "Normal")
    if left_out: out += ["", f"The table counts only bets made at the Normal setting, so the tests stay comparable. {left_out} finished bets were made at another setting."]
    out += ["", "## Latest trades", "", "| Time | Test | Rule | Side | Gap | Price | Result | Profit |", "|---|---|---|---|---|---|---|---|"]
    for r in rows[::-1][:40]: out.append(f"| {r['entered'][5:16].replace('T', ' ')} | {TESTS[r['test']][0]} | {r['rule']} | {r['side']} | {'-' if float(r['gap']) < 0 else '+'}${abs(float(r['gap'])):.0f} | {100*float(r['cost']):.1f}¢ | {r['result'] or 'open'} | {cash(float(r['pnl'])) if r['result'] else ''} |")
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out) + "\n")

def run(stop=None):
    rows, mk, last = ledger.read(CSV), None, 0; page(rows)
    while not (stop and stop.is_set()):
        try:
            if time.time() - last > 30: settle(rows); last = time.time()
            if mk is None or time.time() >= mk["close_ts"]: mk = feeds.open_market()
            left = (mk["close_ts"] - time.time()) / 60 if mk else 0
            if (1 <= left <= 5 or 8 <= left <= 11) and not stopped():
                done = {r["test"] for r in rows if r["ticker"] == mk["ticker"]}; todo = [t for t in switched_on(load_config()) if t not in done]
                if todo:
                    if time.time() - mk.get("move_at", 0) > 60: mk["move"] = feeds.usual_move(); mk["move_at"] = time.time()
                    for group in ([t for t in todo if t != "middle"], [t for t in todo if t == "middle"]):      # asking seven exchanges takes a moment, so the others look first
                        new = look(mk, group) if group else []
                        if not new: continue
                        rows += new; save(rows)
                        for r in new: real_money.follow(r["test"], r)
                        for r in new: print(f"  RULE TEST {r['test']}: {r['side']} x{r['contracts']} at {r['cost']} ({r['rule']}, gap ${r['gap']:+.0f})", flush=True)
        except Exception as e: print(f"  rule tests: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(3)

def start(): threading.Thread(target=run, daemon=True).start()

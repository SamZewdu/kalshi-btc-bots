"""Sam's question of 29 Dec: when should a stop loss sell? Follows the Main bot's bets and notes what four ways of selling early would have made, next to holding to the end.
When sell_early is on, the Main bot sells the way SELL says. A real copy of that bet is then sold too, by bot/real_money.py.

It looks once a minute, just after each full minute, because that is how the test on past bets looked (study/stop_loss.py). A sale is at the price buyers were really offering, and pays a second fee."""
import csv, json, math, threading, time
from . import feeds, ledger
from .strategy import ROOT, fee, load_config
CSV, PAGE = ROOT/"data"/"stop_test.csv", ROOT/"vault"/"Stop loss test.md"
UP, OVER = .05, 3      # "back to 0" counts once the bet was up this much a contract. The speed is measured over this many minutes
WAYS = dict(zero="Profit back to 0, after being up 5¢ a contract", crossed="Bitcoin has crossed the target", soon="Bitcoin is on course to cross within a minute, however far ahead it is", near="The same, but it holds while Bitcoin is far ahead")
SELL = "near"      # the way the Main bot sells. Until 1 Jan 2027 it was "soon"
FAR = .5      # far ahead: this many normal moves for the time left. From there about 7 in 10 past bets won, and selling them made nothing (study/hold_far.py)
PAST = dict(hold=(597, 112), zero=(628, 86), crossed=(670, 75), soon=(688, 55), near=(711, 66))      # dollars made and the worst fall on 2,133 past bets, $10 each
COLS = ["ticker", "entered", "side", "target", "cost", "contracts", "fee", "looks"]+[f"{w}_{k}" for w in WAYS for k in ("left", "sold", "pnl")]+["result", "hold_pnl"]

def read():
    """Bets from before the "near" way existed get what the Main bot did then, which was "soon"."""
    rows = ledger.read(CSV)
    for r in rows:
        if r.get("near_sold") is None: r.update({f"near_{k}": r[f"soon_{k}"] for k in ("left", "sold", "pnl")})
    return rows

def sells(cfg): return bool((cfg.get("sell_early") or {}).get("main_bot"))
def on(cfg): return bool((cfg.get("stop_test") or {}).get("enabled")) or sells(cfg)

def sale(cfg, t):
    """What the Main bot gets if it sells this bet now, or None. Only within half a minute of the look that said so, never on an old one."""
    if t["result"] or not sells(cfg): return None
    from .view import close_of
    r = next((r for r in read()[::-1] if r["ticker"] == t["ticker"]), None); left = (close_of(t["ticker"])-time.time())/60
    if not r or r[SELL+"_sold"] == "" or not 0 <= float(r[SELL+"_left"])-left <= .5: return None
    return dict(left=float(r[SELL+"_left"]), price=float(r[SELL+"_sold"]), pnl=float(r[SELL+"_pnl"]))

def worth(asks, n):
    """What a buyer pays for each of n contracts now, or None. Selling one side fills against people who want to buy it, and they show up as sellers of the other side."""
    left, got = n, 0.0
    for p, size in asks:
        k = min(left, size); got += k*(1-p); left -= k
        if left < 1e-6: return got/n
    return None

def judge(looks):
    """Which ways would sell now. Each look is [minutes left, dollars BTC is on the bet's side of the target, what selling makes a contract after both fees, the lead in normal moves for the time left]; the last one is now. Without that last number it can't tell what is far, and sells like "soon"."""
    left, lead, net = looks[-1][:3]; ahead = (looks[-1][3:] or [None])[0]; before = looks[:-1]; past = [x for x in looks if x[0] <= left+OVER+.5]; mins = past[0][0]-left; speed = (lead-past[0][1])/mins if mins > .5 else 0; course = lead+speed < 0
    return [w for w, yes in (("zero", bool(before) and max(x[2] for x in before) >= UP and net <= 0), ("crossed", lead < 0), ("soon", course), ("near", course and (ahead is None or ahead < FAR))) if yes]

def line(looks, left, move=None):
    """How far on the bet's side of the target BTC has to stay at a check with this many minutes left, or it sells. The same rule as "near" in judge, turned around."""
    past = [x for x in looks if x[0] <= left+OVER+.5]; mins = past[0][0]-left if past else 0; far = past[0][1]/(mins+1) if mins > .5 else 0; return min(far, FAR*move*math.sqrt(left)) if move else far

NEAR = .5      # "might sell" starts within half a normal minute's move of that line. Of the first 8 sales, 7 had the warning 20 seconds ahead, and about half the warnings ended in a sale
def watching(t, r, move, btc, at, now, close):
    """For the page only: where the Main bot would sell its open bet, when it checks next and how close BTC is. It decides nothing. None if there is no open bet."""
    if not t or t["result"]: return None
    looks = json.loads(r["looks"] or "[]") if r else []; start = feeds.iso(t["entered"])+30; minute = now//60; up = 1 if t["side"] == "up" else -1
    if looks and (close-60*looks[-1][0])//60 >= minute or now % 60 > 25 or now < start: minute += 1      # this minute's check is done or missed, so it's the next one
    if minute*60+25 < start: minute += 1
    left = (close-minute*60)/60
    if left < 1: return dict(state="done", side=t["side"])
    far = line(looks, left, move); lead = (btc-float(t["target"]))*up if btc else None; room = None if lead is None else lead-far
    return dict(state="blind" if room is None or now-at > 10 else "past" if room < 0 else "near" if room < NEAR*(move or 0) else "hold", side=t["side"], line=round(float(t["target"])+up*far, 2), check=max(minute*60, start), room=None if room is None else round(room, 2))

def look(r, left, btc, book, move=None):
    """One look at an open bet. Notes the ways that would sell now."""
    sell = worth(book["down" if r["side"] == "up" else "up"], float(r["contracts"])); paid = float(r["cost"])
    if sell is None or sell < .01: return False
    lead = (btc-float(r["target"]))*(1 if r["side"] == "up" else -1); looks = json.loads(r["looks"] or "[]")+[[round(left, 2), round(lead, 2), round(sell-fee(sell)-paid-fee(paid), 4)]+([round(lead/(move*math.sqrt(left)), 3)] if move else [])]; r["looks"] = json.dumps(looks)
    for w in judge(looks):
        if r[w+"_sold"] == "": n = float(r["contracts"]); r.update({w+"_left": round(left, 2), w+"_sold": round(sell, 4), w+"_pnl": round(n*(sell-fee(sell)-paid)-float(r["fee"]), 2)}); print(f"  STOP TEST {r['ticker']}: {w} would sell at {sell:.2f}", flush=True)
    return True

def new(t): return {**dict.fromkeys(COLS, ""), **{k: t[k] for k in ("ticker", "entered", "side", "target", "cost", "contracts", "fee")}}

def settle(rows, main):
    """The Main bot already knows how each bet ended."""
    ends = {t["ticker"]: (t["would"], t["hold_pnl"]) if t["result"] == "sold" else (t["result"], t["pnl"]) for t in main if not ledger.waiting(t)}; changed = False
    for r in rows:
        if r["result"] == "" and r["ticker"] in ends: r.update(result=ends[r["ticker"]][0], hold_pnl=ends[r["ticker"]][1]); changed = True
    return changed

def save(rows):
    CSV.parent.mkdir(exist_ok=True); tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f: w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV); page(rows)

def summary(rows=None):
    """One line for each way: profit, worst fall from a high point, bets it sold, and how many of those would have won."""
    rows = read() if rows is None else rows; done = [r for r in rows if r["result"]]; out = []
    for w, name in dict(hold="Hold to the end", **WAYS).items():
        sold = [r for r in done if w != "hold" and r[w+"_sold"] != ""]; total = top = fall = 0.0
        for r in done: total += float(r[w+"_pnl"] if r in sold else r["hold_pnl"]); top = max(top, total); fall = max(fall, top-total)
        out.append(dict(key=w, name=name, profit=round(total, 2), fall=round(fall, 2), sold=len(sold), won=sum(r["result"] == "won" for r in sold), past=PAST[w]))
    now = next((dict(ticker=r["ticker"], side=r["side"], sold={w: float(r[w+"_sold"]) for w in WAYS if r[w+"_sold"] != ""}) for r in rows[-1:] if not r["result"]), None)
    return dict(n=len(done), ways=out, open=now)

def page(rows):
    s = summary(rows); money = lambda v: ("-" if v < 0 else "+")+f"${abs(v):.2f}"; c = lambda v: f"{100*float(v):.0f}¢" if v != "" else ""
    out = ["# Stop loss test", "", "When should a stop loss sell? This follows every new bet of the Main bot and compares four ways of selling early with holding. "+("Since 29 Dec, 10 PM, the Main bot sells when Bitcoin is on course to cross the target within a minute. Since 1 Jan 2027 it holds while Bitcoin is far ahead. " if sells(load_config()) else "The Main bot holds to the end. ")+"Real bets that copy the Main bot sell when it sells.", "", f"**{s['n']} finished bets so far.** It takes a few hundred to tell the ways apart.", "",
           "| When to sell | Profit | Worst fall | Bets sold early | Of those, would have won | Past bets: profit | Past bets: worst fall |", "|---|---|---|---|---|---|---|"]
    out += [f"| {w['name']} | {money(w['profit'])} | ${w['fall']:.2f} | {w['sold'] if w['key'] != 'hold' else ''} | {w['won'] if w['key'] != 'hold' else ''} | ${w['past'][0]} | ${w['past'][1]} |" for w in s["ways"]]
    out += ["", "- It looks once a minute, and not in the last minute.", f"- **On course to cross:** the speed of the past {OVER} minutes would take Bitcoin over the target within a minute.", f"- **Far ahead:** at least {FAR} normal moves for the time left. Bets from before 1 Jan 2027, 6 PM count the old rule here, because that is what the Main bot did.", "- A sale is at the price buyers were really offering, and pays a second fee.", "- The past bets are 2,133 bets at $10 on the Main bot's early rule. See [[Selling early]].", "",
            "## Latest bets", "", "| Time | Side | Paid | Back to 0 | Crossed | About to cross | Main's rule | Held to the end |", "|---|---|---|---|---|---|---|---|"]
    for r in rows[::-1][:40]: out.append(f"| {r['entered'][5:16].replace('T', ' ')} | {r['side']} | {c(r['cost'])} | "+" | ".join(f"sold at {c(r[w+'_sold'])}: {money(float(r[w+'_pnl']))}" if r[w+"_sold"] != "" else "held" for w in WAYS)+f" | {r['result'] or 'open'} {money(float(r['hold_pnl'])) if r['result'] else ''} |")
    PAGE.parent.mkdir(exist_ok=True); PAGE.write_text("\n".join(out)+"\n")

def run(stop=None):
    from .view import close_of
    rows, seen, checked, move = read(), None, 0, None; begun = min([feeds.iso(r["entered"]) for r in rows], default=time.time()); page(rows)
    while not (stop and stop.is_set()):
        try:
            now = time.time()
            if on(load_config()) and now-checked >= 2:
                checked = now; main = ledger.read(); have = {r["ticker"] for r in rows}
                fresh = [new(t) for t in main if t["ticker"] not in have and not t["result"] and feeds.iso(t["entered"]) >= begun-5]; rows += fresh
                if settle(rows, main) or fresh: save(rows)
                minute = int(now//60)
                for r in rows[-1:]:
                    left = (close_of(r["ticker"])-now)/60
                    if r["result"] or minute == seen or now % 60 > 25 or left < .5 or round(left) < 1 or now-feeds.iso(r["entered"]) < 30: continue
                    btc, at = feeds.coinbase()
                    if now-at > 10: continue
                    try: move = (feeds.usual_move(), now)
                    except Exception: move = move if move and now-move[1] < 900 else None      # an older one is better than none
                    if look(r, left, btc, feeds.book(r["ticker"]), move and move[0]): save(rows)
                    seen = minute
        except Exception as e: print(f"  stop test: {type(e).__name__}: {e}", flush=True); time.sleep(5)
        time.sleep(1)

def start():
    if on(load_config()): threading.Thread(target=run, daemon=True).start()

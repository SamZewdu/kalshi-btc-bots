"""Every paper trade: one CSV row, one Obsidian note, and a refreshed scoreboard."""
import csv, datetime as dt
from . import eager
from .strategy import ROOT, fee, load_config
CSV, SKIPS, VAULT = ROOT/"data"/"paper_trades.csv", ROOT/"data"/"skipped_markets.csv", ROOT/"vault"
COLS = ["ticker","entered","rule","side","robinhood","target","gap","minutes_left","contracts","cost","multiplier","fee","result","settled_at","pnl","eager","need","sold_at","sold_left","sold_price","would","hold_pnl","sold_why"]      # the last six only for a bet it sold early: would is how it ended without selling, sold_why is cash or early for a switch on its card, empty for about to cross

def read(path=None):
    path = path or CSV
    return list(csv.DictReader(open(path))) if path.exists() else []

def write(rows):
    CSV.parent.mkdir(exist_ok=True); tmp = CSV.with_suffix(".tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.DictWriter(f, COLS); w.writeheader(); w.writerows(rows)
    tmp.replace(CSV)

def skip(row):
    """One line for a market the bot didn't enter."""
    SKIPS.parent.mkdir(exist_ok=True); new = not SKIPS.exists()
    with open(SKIPS, "a", newline="") as f:
        w = csv.DictWriter(f, ["closed","ticker","main","late","failed_checks"])
        if new: w.writeheader()
        w.writerow(row)

def settle(t, result):
    """Kalshi says yes or no. A win pays $1 per contract."""
    won = (result == "yes") == (t["side"] == "up"); n, c = float(t["contracts"]), float(t["cost"])
    t["result"] = "won" if won else "lost"; t["pnl"] = round(n * won - n * c - float(t["fee"]), 2); return t

def sell(t, sale):
    """Sold before the end. The bet is over for the bot, and `would` is filled in once the market closes."""
    t.update(result="sold", pnl=sale["pnl"], sold_at=dt.datetime.now().astimezone().isoformat(timespec="seconds"), sold_left=sale["left"], sold_price=sale["price"], sold_why=sale.get("why", ""), would="", hold_pnl=""); return t

def waiting(t): return not t["result"] or t["result"] == "sold" and not t.get("would")      # Kalshi's answer is still needed

def finish(t, result):
    """Kalshi's answer, also for a bet that was already sold: then it only notes what holding would have made."""
    if t["result"] != "sold": return settle(t, result)
    end = settle(dict(t), result); t["would"], t["hold_pnl"] = end["result"], end["pnl"]; return t

def right(t): return "won" in (t["result"], t.get("would"))      # it had picked the side that won, sold early or not

def made(t): return float(t["pnl"] or 0) > 0      # what every page counts as won: it made money. A bet sold at a loss didn't, even if its side won in the end
def needed(x, held):
    """How often bets like these must make money to break even. held: the answer for bets that all hold to the end. Once some were sold early, it follows from the average win and loss."""
    up, down = [float(t["pnl"]) for t in x if made(t)], [-float(t["pnl"] or 0) for t in x if not made(t)]
    if not any(t["result"] == "sold" for t in x) or not up or sum(down) <= 0: return held
    a, b = sum(up)/len(up), sum(down)/len(down); return b/(a+b)

def day(t): return dt.datetime.fromisoformat(t["entered"]).date()

def note(t):
    p = VAULT/"Trades"; p.mkdir(parents=True, exist_ok=True)
    head = "\n".join(f"{k}: {t.get(k) or ''}" for k in COLS)
    (p/f"{t['ticker']}.md").write_text(f"---\n{head}\ntags: [paper-trade]\n---\n\nPretend trade, {t['rule']} rule: bought {t['side']} at "
        f"${float(t['cost']):.3f} with BTC ${float(t['gap']):+.0f} from the target. Result: {t.get('result') or 'open'}.\n\nBack to [[Scoreboard]]\n")

def settings():
    """The rules now in config.yaml, in one line each."""
    try: c = load_config()
    except Exception as e: return [f"- config.yaml has a problem: {e}"]
    def one(r, m):
        if not r["enabled"]: return "off"
        gap = " and ".join([f"${r['min_gap_dollars']:g}"] * (r["min_gap_dollars"] > 0) + [f"{r['min_gap_moves']:g} normal move{'s' if r['min_gap_moves'] != 1 else ''}"] * (r["min_gap_moves"] > 0)) or "any size"
        return f"gap of at least {gap}, {r['min_minutes_left']:g} to {r['max_minutes_left']:g} minutes left, multiplier {m}"
    return [f"- **Main rule:** {one(c['main_rule'], 'above %gx' % c['main_rule']['min_multiplier'])}", f"- **Late rule:** {one(c['late_rule'], 'up to %gx' % c['late_rule']['max_multiplier'])}"]

def scoreboard(rows):
    done = [t for t in rows if t["result"]]
    def line(name, x):
        if not x: return f"| {name} | 0 | | | |"
        n = len(x); w = sum(made(t) for t in x) / n
        need = needed(x, sum(float(t["cost"]) + fee(float(t["cost"])) for t in x) / n)
        return f"| {name} | {n} | {w:.1%} | {need:.1%} | ${sum(float(t['pnl']) for t in x):+.2f} |"
    body = ["# Scoreboard", "", f"Pretend money. The bot rewrites this page every 15 minutes, when a market closes. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "",
            "| Rule | Finished trades | Won | Needed to break even | Profit |", "|---|---|---|---|---|", line("Both", done)]
    body += [line(r, [t for t in done if t["rule"] == r]) for r in ("main", "late")]
    early = [t for t in done if t["result"] == "sold" and t.get("would")]
    if early: kept = sum(float(t["pnl"])-float(t["hold_pnl"]) for t in early); body += ["", f"It sold {len(early)} bets early. That made ${abs(kept):.2f} {'more' if kept >= 0 else 'less'} than holding them. Won counts only bets that made money, so a bet sold at a loss counts as lost."]
    body += eager.table(rows) + ["", "## Settings in use", ""] + settings() + ["", "## By day", "", "| Day | Trades | Profit |", "|---|---|---|"]
    for d in sorted({day(t) for t in done}, reverse=True):
        x = [t for t in done if day(t) == d]; body.append(f"| {d} | {len(x)} | ${sum(float(t['pnl']) for t in x):+.2f} |")
    body += ["", "## Latest trades", ""] + [f"- [[{t['ticker']}]] {t['rule']}, {t['side']}, {t['result'] or 'open'} {t['pnl']}" for t in rows[::-1][:20]]
    body += ["", "## Why recent markets were skipped", "", "| Closed | Main rule | Late rule | Failed price checks |", "|---|---|---|---|"]
    body += [f"| {k['closed'][5:]} | {k['main']} | {k['late']} | {k['failed_checks']} |" for k in read(SKIPS)[::-1][:24]]
    VAULT.mkdir(exist_ok=True); (VAULT/"Scoreboard.md").write_text("\n".join(body) + "\n")

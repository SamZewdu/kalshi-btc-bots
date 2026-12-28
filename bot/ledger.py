"""Every paper trade: one CSV row, one Obsidian note, and a refreshed scoreboard."""
import csv, datetime as dt
from . import eager
from .strategy import ROOT, fee, load_config
CSV, SKIPS, VAULT = ROOT/"data"/"paper_trades.csv", ROOT/"data"/"skipped_markets.csv", ROOT/"vault"
COLS = ["ticker","entered","rule","side","robinhood","target","gap","minutes_left","contracts","cost","multiplier","fee","result","settled_at","pnl","eager","need"]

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
        n = len(x); w = sum(t["result"] == "won" for t in x) / n
        need = sum(float(t["cost"]) + fee(float(t["cost"])) for t in x) / n
        return f"| {name} | {n} | {w:.1%} | {need:.1%} | ${sum(float(t['pnl']) for t in x):+.2f} |"
    body = ["# Scoreboard", "", f"Pretend money. The bot rewrites this page every 15 minutes, when a market closes. Last update: {dt.datetime.now():%b %-d, %-I:%M %p}.", "",
            "| Rule | Finished trades | Won | Needed to break even | Profit |", "|---|---|---|---|---|", line("Both", done)]
    body += [line(r, [t for t in done if t["rule"] == r]) for r in ("main", "late")]
    body += eager.table(rows) + ["", "## Settings in use", ""] + settings() + ["", "## By day", "", "| Day | Trades | Profit |", "|---|---|---|"]
    for d in sorted({day(t) for t in done}, reverse=True):
        x = [t for t in done if day(t) == d]; body.append(f"| {d} | {len(x)} | ${sum(float(t['pnl']) for t in x):+.2f} |")
    body += ["", "## Latest trades", ""] + [f"- [[{t['ticker']}]] {t['rule']}, {t['side']}, {t['result'] or 'open'} {t['pnl']}" for t in rows[::-1][:20]]
    body += ["", "## Why recent markets were skipped", "", "| Closed | Main rule | Late rule | Failed price checks |", "|---|---|---|---|"]
    body += [f"| {k['closed'][5:]} | {k['main']} | {k['late']} | {k['failed_checks']} |" for k in read(SKIPS)[::-1][:24]]
    VAULT.mkdir(exist_ok=True); (VAULT/"Scoreboard.md").write_text("\n".join(body) + "\n")

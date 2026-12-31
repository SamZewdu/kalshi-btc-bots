"""What the Main bot's bets would have cost on Polymarket US, from the recorded offers (study/record_polyus.py). Uses the Polymarket bot's own code: the first picture made after each bet, its fee, its sales.
    uv run python study/main_on_polymarket.py"""
import json, sys; from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R)); from bot import feeds, ledger, polymain as p
D = Path(sys.argv[1]) if len(sys.argv) > 1 else R/"data"; o = p.DEFAULTS; pics, ends = {}, {}
for f in sorted((D/"poly_us").glob("*.jsonl")):
    for line in open(f):
        if '"kind":"k"' in line[:12]: continue
        r = json.loads(line)
        if r["kind"] == "p" and r["taken"] and r["state"] == "MARKET_STATE_OPEN": pics.setdefault(r["start"]+900, []).append(r)
        if r["kind"] == "r" and r["poly"] is not None: ends[r["start"]+900] = "yes" if r["poly"] > .5 else "no"
both, missed = [], 0
for t in ledger.read(D/"paper_trades.csv"):
    close, at = p.close_of(t["ticker"]), feeds.iso(t["entered"])
    if close not in pics or close not in ends or not t["result"]: continue
    first = lambda after: next((x for x in sorted(pics[close], key=lambda x: x["taken"]) if after <= x["taken"] < close-p.LAST), None); x = first(at); r = x and x["taken"]-at <= p.LATE and p.buy(t, x["taken"], x, o)
    if not r: missed += 1; continue
    if t["result"] == "sold" and (y := first(feeds.iso(t["sold_at"]))) and (z := p.sale(r, y["taken"], y, o)): ledger.sell(r, z)
    ledger.finish(r, ends[close]); both.append((r, t))
n = len(both); avg = lambda v: sum(v)/n; print(f"{n} bets on both, {missed} missed. Average wait {avg([r['waited'] for r, _ in both]):.0f} seconds")
for name, k in (("Polymarket", 0), ("Kalshi", 1)): x = [b[k] for b in both]; print(f"{name:11} price {100*avg([float(r['cost']) for r in x]):.2f}c  fees ${sum(float(r['fee']) for r in x):.2f}  profit ${sum(float(r['pnl']) for r in x):+.2f}  sold {sum(r['result'] == 'sold' for r in x)}")
d = [100*(float(t["cost"])-float(r["cost"])) for r, t in both]; print(f"Polymarket was cheaper by {avg(d):+.2f}c on average, from {min(d):+.1f} to {max(d):+.1f}. Cheaper {sum(v > 0 for v in d)}, the same {sum(v == 0 for v in d)}, dearer {sum(v < 0 for v in d)}")
print("Same outcome on both sites:", sum(('won' in (r['result'], r['would'])) == ledger.right(t) for r, t in both), "of", n)

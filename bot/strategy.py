"""The entry decision. The live bot and the backtest both use this one function, so they always agree."""
import math, pathlib, yaml
ROOT = pathlib.Path(__file__).parent.parent
FEE_RATE = 0.07     # Kalshi's standard taker fee: 0.07 x price x (1 - price) per contract

def stopped(): return (ROOT/"STOP").exists()      # make a file called STOP in the project folder and nothing buys until you delete it

def fee(p): return FEE_RATE * p * (1 - p)

def load_config(path=ROOT/"config.yaml"):
    c = yaml.safe_load(open(path)); a, b, m = c["main_rule"], c["late_rule"], c["money"]
    for r in (a, b):
        if r["min_minutes_left"] > r["max_minutes_left"]: raise ValueError("min_minutes_left is above max_minutes_left")
        r.setdefault("min_gap_moves", 0)
        if r["min_gap_dollars"] < 0 or r["min_gap_moves"] < 0: raise ValueError("a minimum gap can't be negative")
    if a["min_multiplier"] < 1 or b["max_multiplier"] < 1: raise ValueError("a multiplier can't be below 1")
    if min(m.values()) <= 0: raise ValueError("the money settings must be above 0")
    return c

def moves(gap, move, minutes_left):
    """The gap in 'normal moves': 1 means as far as BTC normally travels in the time left. `move` is its usual dollars in one minute, from the past hour."""
    return abs(gap) / (move * math.sqrt(minutes_left)) if move and minutes_left > 0 else 0

def needed(rule, move, minutes_left):
    """The gap this rule needs right now, in dollars."""
    return max(rule["min_gap_dollars"], rule.get("min_gap_moves", 0)*(move or 0)*math.sqrt(max(minutes_left, 0)))

def decide(cfg, price, target, minutes_left, cost_up, cost_down, move=None):
    """-> (side, rule, reason). side is 'up', 'down' or None. cost_* is dollars per $1 contract."""
    gap = price - cfg["price"]["robinhood_offset"] - target
    side, cost = ("up", cost_up) if gap > 0 else ("down", cost_down)
    if gap == 0 or not cost or not 0 < cost < 1: return None, None, "nothing to buy"
    mult, why = 1 / cost, []
    a, b = cfg["main_rule"], cfg["late_rule"]
    for name, r, ok in (("main", a, mult > a["min_multiplier"]), ("late", b, mult <= b["max_multiplier"])):
        if not r["enabled"]: continue
        if not r["min_minutes_left"] <= minutes_left <= r["max_minutes_left"]: continue
        if not ok: why.append(f"{name}: multiplier {mult:.2f}x"); continue
        if abs(gap) < r["min_gap_dollars"]: why.append(f"{name}: gap ${abs(gap):.0f} under ${r['min_gap_dollars']}"); continue
        need = r.get("min_gap_moves", 0)
        if need and moves(gap, move, minutes_left) < need: why.append(f"{name}: gap is {moves(gap, move, minutes_left):.1f} normal moves, under {need:g}"); continue
        return side, name, f"gap ${gap:+.0f}, {mult:.2f}x, {minutes_left:.1f} min left"
    return None, None, "; ".join(why) or "outside both time windows"

"""How each eagerness setting would have done on past markets. Saves bot/eager_past.json, which the page shows. Run from the project folder: uv run python study/eager_levels.py"""
import json, sys, numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore"); sys.path[:0] = [".", "study"]
from concurrent.futures import ProcessPoolExecutor
from bot import eager, side; from bot.backtest import trades; from bot.strategy import load_config, fee
from common import load as common_load, boot, BEST
def sums(y, days):
    lo, hi = boot(y); return dict(n=len(y), per_day=round(len(y)/days, 2), won=round(float(y.win.mean()), 4), needed=round(float((y.cost+fee(y.cost)).mean()), 4), cents=round(100*y.pnl.mean(), 2), lo=round(100*lo, 2), hi=round(100*hi, 2))
def rules(job):
    """The same decide() as the bots, with every gap scaled."""
    base, share, most = job; c = {**load_config(), **json.loads(json.dumps(base))}
    for r in (c["main_rule"], c["late_rule"]):
        for k in ("min_gap_dollars", "min_gap_moves"): r[k] *= share
    d = common_load(folder=BEST); days = d.day.nunique(); return sums(trades(c, d[(d.left <= 12) & (d.cost <= most+1e-9)]), days)
def chance():
    """The chance bot, learned on earlier months only and judged month by month."""
    from improve import load, first, fit
    d = load(); d = d[(d.spread <= .0301) & d.left.between(1, 14)].copy(); zc, t, p = d.z.clip(-6, 6), d.left/10, d.mid.clip(.004, .996); L = np.log(p/(1-p)); F = np.c_[np.ones(len(d)), zc, zc*t, zc*np.abs(zc)/3, L, L*t, L*np.abs(L)/5]
    month = d.day.str[:7].values; months = sorted(set(month)); d["p"] = np.nan; y = d.yes.values.astype(float)
    for k in months[2:]: a, b = month < k, month == k; d.loc[b, "p"] = 1/(1+np.exp(-F[b]@fit(F[a], y[a])))
    d = d.dropna(subset=["p"]); d["win"] = d.up == d.yes; d["cost"] = np.where(d.up, d.ask, 1-d.bid); d["pnl"] = d.win-d.cost-fee(d.cost); d["edge"] = np.where(d.up, d.p, 1-d.p)-d.cost-fee(d.cost)
    return [sums(first(d[(d.edge >= .02*s) & (d.cost > .30)]), d.day.nunique()) for s in eager.SHARE]
def dips():
    """The dip bot: the main rule's pick, bought once it's cheap enough and BTC is still ahead."""
    from dip_bot import table, picks, later
    o = {k: v for k, v in load_config()["dip_bot"].items() if k != "enabled"}; d = table(); out = []
    for s in eager.SHARE:
        x = later(d, picks(d, s)); x = x[(x.rule == "main")&(x.cost > 0)&(x.cost < 1)&(x["drop"] >= o["min_drop_cents"]/100-1e-9)&(x.my >= o["still_ahead_moves"])]; out.append(sums(x.drop_duplicates("ticker"), d.day.nunique()))
    return out, o
def offers():
    from improve import load, first
    d = load(); d = d[d.spread <= .0301]; z = d.z.abs(); days = d.day.nunique()
    return [dict(per_day=round(len(first(d[(d.left.between(8, 11) & (d.mult > 1.2) & (z >= s)) | (d.left.between(2, 5) & (d.mult <= 1.2) & (d.gap >= 300*s))]))/days, 2)) for s in eager.SHARE]
if __name__ == "__main__":
    c = load_config(); mine = {k: c[k] for k in ("main_rule", "late_rule", "price")}
    with ProcessPoolExecutor(6) as p:
        jobs = {k: [p.submit(rules, (b, s, m)) for s in eager.SHARE] for k, b, m in (("main", mine, 1), ("coinbase", side.RULES, 1), ("late98", side.LATE_ONLY, .98))}; ch, li, di = p.submit(chance), p.submit(offers), p.submit(dips)
        out = {k: [f.result() for f in v] for k, v in jobs.items()}; out.update(chance=ch.result(), limit=li.result(), dip=di.result()[0])
    out["measured_with"] = dict(rules=[mine["main_rule"], mine["late_rule"]], edge=c["chance_bot"]["min_edge_cents"], dip=di.result()[1]); eager.PAST.write_text(json.dumps(out, indent=1))
    for k in eager.BOTS:
        for n, r in zip(eager.NAMES, out[k]): print(f"{k:9}{n:13}", r)

"""Teaches the chance bot from every past market and saves what it learned to bot/chance_model.json. Run from the study folder: uv run python fit_chance.py"""
import json, sys, numpy as np; sys.path.insert(0, "..")
from improve import load, fit; from bot.chance import facts, MODEL, chance
d = load(); d = d[(d.spread <= .0301) & d.left.between(1, 14)]
X = np.array([facts(z, l, m) for z, l, m in zip(d.z, d.left, d.mid)]); w = fit(X, d.yes.values.astype(float))
MODEL.write_text(json.dumps(dict(weights=[round(float(v), 6) for v in w], learned_from=f"{d.day.min()} to {d.day.max()}", markets=int(d.ticker.nunique())), indent=1)); print(MODEL.read_text())
for z, l, m in ((1, 10, .8), (1, 10, .75), (0, 10, .5), (2, 3, .97), (-1, 10, .2)): print(f"gap {z:+} normal moves, {l} min left, Kalshi says {m:.0%}: chance of Up {chance(z, l, m, w):.1%}")

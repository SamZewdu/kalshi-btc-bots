"""Build charts.html: your settings and the whole price history in one page. The page redoes the backtest itself when you move a slider."""
import base64, json, sys, webbrowser, numpy as np
from .strategy import ROOT, load_config
sys.path.insert(0, str(ROOT/"study")); from common import load, BEST

def build(folder=BEST, out=ROOT/"charts.html"):
    cfg = load_config(); d = load(folder=folder).sort_values(["close_ts","ts"]); days = sorted(d.day.unique())
    m = d.drop_duplicates("ticker"); idx = dict(zip(m.ticker, range(len(m)))); k = d.ticker.map(idx).values*14 + d.left.values - 1
    bid, ask, gap = np.zeros(len(m)*14, "<u2"), np.zeros(len(m)*14, "<u2"), np.zeros(len(m)*14, "<i4")
    bid[k] = (d.bid*1000).round(); ask[k] = (d.ask*1000).round(); gap[k] = (d.delta*100).round(); mv = np.zeros(len(m)*14, "<f4"); mv[k] = d.vol
    day = m.day.map({x:i for i,x in enumerate(days)}).values.astype("<u2"); yes = m.yes.values.astype("u1")
    b = lambda a: base64.b64encode(a.tobytes()).decode()
    ideas = ROOT/"data"/"ideas.json"
    data = dict(days=days, bid=b(bid), ask=b(ask), gap=b(gap), mv=b(mv), day=b(day), yes=b(yes), cfg=cfg, ideas=json.loads(ideas.read_text()) if ideas.exists() else None)
    html = (ROOT/"bot"/"chart.html").read_text().replace("/*DATA*/null", json.dumps(data).replace("</", "<\\/"))
    out.write_text(html); return out

def run(show=True):
    f = build(); print(f"Charts saved to {f}")
    if show: webbrowser.open(f.as_uri())

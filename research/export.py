"""Saves the tested predictions' weights for the live bot (bot/predict_model.json). Same teaching as in the exams: markets from 30 Jun to 27 Dec 2026.
   uv run --no-sync --with scikit-learn python research/export.py WHERE.json"""
import json, sys; sys.path[:0] = ["research", "study", "."]
import judge as j
code = json.loads(j.EXAMS.read_text())["predict"]["code"]; e = {}; exec(compile(code, "exam", "exec"), e); d = j.data("learn"); a = e["more"](d); names = ["q", "qq", "bz", "bs", "split"]
w = e["fit"](e["grow"](a, names), a.yes.values.astype(float), a.q.values, 300.); json.dump(dict(names=names, taught=int(d.ticker.nunique()), since=d.day.min(), until=d.day.max(), weights=[float(x) for x in w]), open(sys.argv[1], "w"), indent=1); print(w.round(4))

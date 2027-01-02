import copy, datetime as dt, pytest
from bot.strategy import decide, load_config, fee
from bot import paper, ledger, eager
@pytest.fixture(autouse=True)
def _own_files(tmp_path, monkeypatch):      # so the tests don't depend on, or change, your sliders and the AI's log
    from bot import ai
    monkeypatch.setattr(eager, "FILE", tmp_path/"eager.json"); ai._mind.clear()
    for k, f in dict(LOG="ai_log.csv", SIGNS="signs.csv", WAITING="ai_waiting.json", PAGE="AI.md").items(): monkeypatch.setattr(ai, k, tmp_path/f)
C = load_config(); C["main_rule"].update(min_minutes_left=8, max_minutes_left=11, min_multiplier=1.2, min_gap_dollars=100)
C["late_rule"].update(enabled=True, min_minutes_left=1, max_minutes_left=5, max_multiplier=1.2, min_gap_dollars=300); C["price"]["robinhood_offset"] = 0; C["main_rule"]["min_gap_moves"] = C["late_rule"]["min_gap_moves"] = 0      # so the tests don't depend on your settings
C["money"].update(dollars_per_trade=10, max_loss_per_day=50, max_trades_per_day=3)
def go(gap, left, up=.7, down=.3): return decide(C, 50000+gap, 50000, left, up, down)[:2]
def gold_line(now, target=3500, gap=6., step=.8): return [[now-3600+i, target+gap+(step if (i//60) % 2 else 0)] for i in range(3601)]
def test_gold_rule(tmp_path, monkeypatch):
    import math; from bot import gold, real_money, view
    now = 1.8e9//900*900+300; mk = dict(ticker="KXGOLD15M-26DEC292315-15", target=3500, close_ts=now+600); o = gold.settings({}); b = dict(up=[(.75, 500)], down=[(.26, 500)]); v = gold.view(mk, gold_line(now), b, now, o)
    assert v["side"] == "up" and v["left"] == 10 and .7 < v["move"] < 1 and gold.decide(v) and gold.bet(mk, v)["cost"] == .75 and v["contracts"] == pytest.approx(13.33, abs=.01)
    no = lambda line=None, book=b, m=mk, at=now: not gold.decide(gold.view(m, gold_line(at) if line is None else line, book, at, o))
    assert no(gold_line(now, gap=1)) and no(book=dict(up=[(.84, 500)], down=[(.17, 500)])) and no(book=dict(up=[(.75, 500)], down=[(.30, 500)])) and no(book=dict(up=[], down=b["down"])) and no([]) and no(gold_line(now-11)) and no(gold_line(now)[-1200:]) and no(gold_line(now, step=0))
    assert no(m=dict(mk, close_ts=now+661)) and no(m=dict(mk, close_ts=now+419)); assert gold.view(mk, gold_line(now, gap=-9), b, now, o)["side"] == "down" and gold.view(mk, gold_line(now, gap=0, step=0), b, now, o)["side"] == "up"
    assert "gold" not in real_money.BOTS and view.close_of(mk["ticker"]) % 900 == 0
def test_gold_runs_once_per_market_and_settles(tmp_path, monkeypatch):
    import time; from bot import gold, feeds, view
    monkeypatch.setattr(gold, "CSV", tmp_path/"g.csv"); monkeypatch.setattr(gold, "PAGE", tmp_path/"g.md"); monkeypatch.setattr(gold, "_now", {}); monkeypatch.setattr(gold, "load_config", lambda: dict(gold_bot=dict(enabled=True))); T = [time.time()//900*900+300.5+900]
    class Stop:
        n = 0
        def is_set(s): s.n += 1; T[0] += 2; return s.n > 40
    mk = dict(ticker="KXGOLD15M-26DEC292315-15", target=3500, close_ts=T[0]//900*900+900); asked = []
    monkeypatch.setattr(gold.time, "time", lambda: T[0]); monkeypatch.setattr(gold.time, "sleep", lambda s: None); monkeypatch.setattr(feeds, "open_market", lambda s: asked.append(s) or mk); monkeypatch.setattr(feeds, "kalshi_line", lambda t, since: gold_line(int(T[0]))); monkeypatch.setattr(feeds, "book", lambda t: dict(up=[(.75, 500)], down=[(.26, 500)])); monkeypatch.setattr(feeds, "result", lambda t: (None, None))
    gold.run(Stop()); rows = gold.ledger.read(gold.CSV); assert len(rows) == 1 and asked == ["KXGOLD15M"] and rows[0]["side"] == "up"; m, q = gold.known(); assert m["ticker"] == mk["ticker"] and q["gap_ok"] and q["price_ok"] and q["side"] == "up"
    monkeypatch.setattr(feeds, "result", lambda t: ("yes", 3510)); gold.settle(rows); assert rows[0]["result"] == "won" and rows[0]["pnl"] > 3 and "| 1 | 100.0%" in gold.PAGE.read_text(); T[0] = mk["close_ts"]+1; assert gold.known() == (None, None)
def test_winners_counts_what_they_hold(monkeypatch):
    from bot import winners as w; t = lambda side, out, n, tx="a", who="x": dict(side=side, outcome=out, size=n, price=.5, transaction_hash=tx, proxy_wallet=who, slug="btc-updown-15m-900")
    assert w.profits([t("BUY", "Up", 10), t("SELL", "Up", 4), t("BUY", "Down", 10, who="y")], True) == {"x": 3, "y": -5} and [w.moved(t(*x, 5)) for x in (("BUY", "Up"), ("SELL", "Down"), ("SELL", "Up"), ("BUY", "Down"))] == [5, 5, -5, -5]
    feed = {"x": [t("BUY", "Up", 3), t("BUY", "Up", 3)], "y": [t("SELL", "Up", 9)], "z": [t("BUY", "Up", 4)]}; asked = []
    def ask(url, tries=6, **p):
        if url == w.GAMMA: return [dict(conditionId="c")]
        asked.append(p); return dict(data=feed[p["user"]], pagination=dict(next_cursor=None))
    monkeypatch.setattr(w, "ask", ask); x = w.Watch(["x", "y", "z"], 900.); assert x.refresh() and x.net == {"x": 6, "y": -9, "z": 4} and x.count() == (1, 1)      # the same fill twice in one transaction counts twice, and 4 shares are too few
    feed["x"].append(t("SELL", "Up", 20, "b")); assert x.refresh() and x.net["x"] == -14 and x.count() == (0, 2) and all(p["condition"] == "c" for p in asked) and asked[-1]["start"] > asked[0]["start"]
    feed.pop("x"); feed.pop("y"); assert x.refresh() is False and x.net["x"] == -14      # too few answers: it doesn't decide
def test_winners_are_the_steadiest_of_the_past_30_days(tmp_path, monkeypatch):
    import pandas as pd; from bot import winners as w; monkeypatch.setattr(w, "DAYS", tmp_path); day = 20000; f = lambda d: tmp_path/f"{dt.date.fromordinal(719163+d)}.parquet"
    rows = lambda who, n, p, swing=1.: [(i, who, p+(swing if i % 2 else -swing)) for i in range(n)]
    for d in range(day-30, day): pd.DataFrame(rows("busy", 10, 1.)+rows("big", 10, 2., 50.)+rows("loser", 10, -1.)+rows("rare", 1, 500.), columns=["start", "wallet", "pnl"]).to_parquet(f(d))
    pd.DataFrame(rows("tomorrow", 500, 99.), columns=["start", "wallet", "pnl"]).to_parquet(f(day)); assert w.rank(day) == [("busy", 300, 300), ("big", 600, 300)]
    for d in range(day-30, day-27): f(d).unlink()
    assert w.rank(day) == []
def test_winners_bets_once_and_settles(tmp_path, monkeypatch):
    import time; from bot import winners as w, feeds, view, real_money; T = [time.time()//900*900+900+.5]; R = w.RULE; T[0] += 60*(15-R["first"]); n = [R["need"]-1]; looks = []
    for k in ("CSV", "PAGE"): monkeypatch.setattr(w, k, tmp_path/k)
    monkeypatch.setattr(w, "_now", dict(best=[("x", 1., 100)])); monkeypatch.setattr(w, "load_config", lambda: dict(winners_bot=dict(enabled=True))); monkeypatch.setattr(w.time, "time", lambda: T[0]); monkeypatch.setattr(w.time, "sleep", lambda s: T.__setitem__(0, T[0]+s))
    mk = dict(ticker="KXBTC15M-26DEC291745-45", target=50000, close_ts=T[0]//900*900+900); b = dict(up=[(.61, 500)], down=[(.40, 500)])
    monkeypatch.setattr(feeds, "open_market", lambda: mk); monkeypatch.setattr(feeds, "book", lambda t: b); monkeypatch.setattr(feeds, "coinbase", lambda: (50010, T[0])); monkeypatch.setattr(feeds, "result", lambda t: (None, None))
    class Watch:
        def __init__(s, wallets, opened): assert wallets == ["x"] and opened == mk["close_ts"]-900
        def refresh(s): looks.append(T[0]); return True
        def count(s): return (1, 1+n[0]) if len(looks) < 2 else (1, 1+R["need"])
    monkeypatch.setattr(w, "Watch", Watch)
    class Stop:
        k = 0
        def is_set(s): s.k += 1; return s.k > 130
    w.run(Stop()); rows = w.ledger.read(w.CSV); assert len(rows) == 1 and len(looks) == 2 and rows[0]["side"] == "down" and rows[0]["on_down"] == str(1+R["need"]) and float(rows[0]["cost"]) == .4 and "winners" not in real_money.BOTS
    s = view.winners_signal(w.settings({}), dict(ticker=mk["ticker"], close=T[0]+60*(R["last"]+.5)), b, T[0], dict(up=1, down=1+R["need"], problem="")); assert s["state"] == "buy" and s["side"] == "down" and view.winners_signal(w.settings({}), dict(ticker="x", close=T[0]+600), b, T[0], None)["state"] != "buy"
    assert w.bet(mk, 9, 0, 1, dict(up=[(.7, 500)], down=[(.4, 500)]), w.settings({}), T[0]) is None and w.bet(mk, 9, 0, 1, dict(up=[], down=b["down"]), w.settings({}), T[0]) is None
    monkeypatch.setattr(feeds, "result", lambda t: ("no", 49990)); w.settle(rows); assert rows[0]["result"] == "won" and rows[0]["pnl"] > 14 and "| 1 | 100.0%" in w.PAGE.read_text()
def test_every_bot_has_a_guide_that_follows_its_settings():
    from bot import guide, view
    cfg = load_config(); cfg["late_rule"]["enabled"] = True; cfg["main_rule"].update(min_minutes_left=8, max_minutes_left=11, min_multiplier=1.2, min_gap_dollars=0, min_gap_moves=1); text = lambda g: " ".join([g["idea"], g["example"], g["know"], *(x for s in g["steps"] for x in s)])
    for k, _, _ in view.BOTS:
        for n in range(5) if k in eager.BOTS else [None]: g = guide.rules(k, cfg, n); assert g["windows"] and len(g["steps"]) >= 3 and "nan" not in text(g) and "None" not in text(g)
    at = lambda n, k="main": text(guide.rules(k, cfg, n)); assert "gap of $60." in at(2) and "at least 1 normal move," in at(2) and "gap of $30." in at(4) and "0.5 normal moves" in at(4) and "$150" in at(4) and "$450" in at(0)
    assert "at least 2¢" in at(2, "chance") and "at least 1¢" in at(4, "chance"); eager.save("main", 4); assert text(guide.rules("main", cfg)) == at(4) and eager.rules(cfg, "main", 2)["main_rule"]["min_gap_moves"] == 1
    cfg["main_rule"].update(max_minutes_left=12, min_multiplier=1.25); assert "12 to 8 minutes left" in at(2) and "80¢" in at(2) and guide.rules("main", cfg)["windows"][0] == [12, 8] and "12 to 8" in at(2, "dip") and "12 to 8" not in at(2, "coinbase")
    cfg["late_rule"]["enabled"] = False; assert len(guide.rules("main", cfg)["windows"]) == 1; cfg["main_rule"]["enabled"] = False; assert guide.rules("main", cfg)["windows"] == [] and guide.rules("new", cfg) is None
def test_main():
    assert go(120, 10) == ("up", "main"); assert go(-120, 10, .3, .7) == ("down", "main")
    assert go(99, 10) == (None, None); assert go(120, 7.9) == (None, None); assert go(120, 11.1) == (None, None)
    assert go(500, 10, .84) == (None, None)            # below 1.2x, too early for the late rule
def test_high_multiplier_alone_is_not_enough(): assert go(20, 10, .5) == (None, None)
def test_main_never_buys_below_its_lowest_multiplier():
    """Sam, 1 Jan 2027: 1.2x is the lowest the Main bot, and real bets that copy it, may buy at."""
    from bot import eager, real_money as rm, guide; c = load_config(); assert c["main_rule"]["min_multiplier"] == 1.2
    got = [(k/1000, left) for level in range(5) for gap in (20, 90, 310, 900) for left in (.5, 1, 2, 4, 5, 6, 8, 9.5, 11, 13) for k in range(600, 1000, 3) if decide(eager.rules(c, "main", level), 50000+gap+c["price"]["robinhood_offset"], 50000, left, k/1000, 1-k/1000, 10)[0]]
    assert got and min(1/p for p, _ in got) > 1.2 and all(8 <= left <= 11 for _, left in got) and float(rm.best_offer(.833, "main", c, dict(max_worse_cents=5), "main")) <= 1/1.2
    assert guide.rules("main", c)["windows"] == [[11, 8]] and "nearly always win" not in str(guide.rules("main", c)) and "changed since" not in eager.choices("main", c)[2]["past"]+eager.choices("dip", c)[2]["past"]
def test_won_means_it_made_money(monkeypatch):
    """A bet sold at a loss is never a win, even if its side won in the end."""
    from bot import view; x = [dict(result="won", would="", pnl=2), dict(result="won", would="", pnl=2), dict(result="sold", would="won", pnl=-4), dict(result="sold", would="lost", pnl=1)]
    assert [ledger.made(t) for t in x] == [True, True, False, True] and ledger.right(x[2]); assert ledger.needed(x, .8) == pytest.approx(4/(4+5/3)) and ledger.needed(x[:2], .8) == .8 and ledger.needed([x[0], dict(result="lost", pnl=-8)], .8) == .8      # only sales change what it takes to break even
    for more in (1, -3): y = x+[dict(result="sold", would="", pnl=more)]; assert (sum(map(ledger.made, y))/len(y) > ledger.needed(y, .8)) == (sum(t["pnl"] for t in y) > 0)
    rows = [dict(bot="main", rule="main", eager="Normal", price=.8, ticker=f"T{i}", held=0, **t) for i, t in enumerate(x[:3])]; real = view.bets; monkeypatch.setattr(view, "bets", lambda c: (rows, {}, real(c)[2])); b = view.state()["bots"][0]; assert b["won"] == 2 == b["split"]["Normal"]["won"] and b["finished"] == 3      # its side won all three
def test_page_says_what_late_bets_do_to_the_win_rate(monkeypatch):
    from bot import view; row = lambda i, rule, res: dict(bot="coinbase", rule=rule, result=res, would="", pnl=1, eager="Normal", price=.8, ticker=f"T{i}"); rows = [row(1, "main", "won"), {**row(2, "main", "lost"), "pnl": -1}, row(3, "late", "won")]; real = view.bets; monkeypatch.setattr(view, "bets", lambda c: (rows, {}, real(c)[2])); said = lambda: next(b["late"] for b in view.state()["bots"] if b["key"] == "coinbase")
    card = lambda: next(b for b in view.state()["bots"] if b["key"] == "coinbase"); c = card(); assert "leaves out 1 old late bet that" in said() and "made +$1.00" in said() and (c["finished"], c["judged"], c["won"], c["profit"]) == (3, 2, 1, 1) and c["split"]["Normal"]["judged"] == 2; rows.pop(); assert said() == "" and card()["won"] == 1
    rows[:] = [row(3, "late", "won")]; c = card(); assert (c["finished"], c["judged"], c["won"], c["needed"]) == (1, 0, 0, None)
def test_no_bot_has_a_rule_that_buys_under_the_lowest_multiplier():
    """Sam, 1 Jan 2027: no more bets that risk a lot to win a little."""
    from bot import guide, limit, side, view; c = load_config(); assert not any(r["enabled"] for r in (c["late_rule"], side.RULES["late_rule"], limit.test_config(c)["late_rule"]))
    for k in ("main", "coinbase", "middle", "limit"): assert guide.rules(k, c)["windows"] == [[11, 8]] and "nearly always win" not in str(guide.rules(k, c)) and next(b["windows"] for b in view.state()["bots"] if b["key"] == k) == [[11, 8]]
def test_late_at_98_is_shut_down_but_its_bets_are_kept(monkeypatch, tmp_path):
    from bot import coach, eager, real_money as rm, selling, side, view; c = load_config(); gone = lambda x: "late98" not in x
    assert gone(side.switched_on(c)) and gone([k for k, *_ in view.BOTS]) and gone(rm.BOTS) and gone(eager.BOTS) and gone(coach.MOVES) and gone(selling.books()) and not [k for k in coach.IDEAS if "late" in k]
    old = dict(ticker="KXBTC15M-26DEC291745-45", test="late98", cost=.97, contracts=10, pnl=.3, fee=.02, result="won", side="up", entered="2026-12-29T17:41:00-05:00", gap=310, minutes_left=4, rule="late"); read = ledger.read; monkeypatch.setattr(ledger, "read", lambda p=None: [old] if p and p.name == "rule_tests.csv" else [])
    assert view.bets(c)[0] == [] and "late98" in side.TESTS
def test_late():
    assert go(300, 4, .97) == ("up", "late"); assert go(299, 4, .97) == (None, None); assert go(300, 5.1, .97) == (None, None)
    assert go(300, .5, .97) == (None, None); assert go(300, 4, .7) == (None, None)
def test_offset():
    c = copy.deepcopy(C); c["price"]["robinhood_offset"] = 30; assert decide(c, 50120, 50000, 10, .7, .3)[0] is None
def test_fill_walks_the_book():
    n, c = paper.fill([(.5, 10), (.6, 100)], 10); assert n == pytest.approx(18.33, abs=.01) and c == pytest.approx(10/18.333, abs=.001)
    assert paper.fill([(.5, 1)], 10) == (0, None)
def T(**k): return {**dict(ticker="X", entered=dt.datetime.now().astimezone().isoformat(), side="up", contracts="10", cost="0.8", fee="0.11", result="", pnl="", rule="main"), **k}
def test_settle():
    assert ledger.settle(T(), "yes")["pnl"] == 1.89; assert ledger.settle(T(), "no")["pnl"] == -8.11; assert ledger.settle(T(side="down"), "no")["result"] == "won"
def test_limits():
    d = dt.date.today(); assert paper.blocked(C, [], d) is None
    assert paper.blocked(C, [T(result="lost", pnl="-41")], d) == "daily loss limit"
    assert paper.blocked(C, [T(contracts="60")], d) == "daily loss limit"          # open trades count as at risk
    assert paper.blocked(C, [T(result="won", pnl="1")]*3, d) == "daily trade limit"
    free = copy.deepcopy(C); del free["money"]["max_trades_per_day"]; assert paper.blocked(free, [T(result="won", pnl="1")]*96, d) is None and paper.blocked(free, [T(result="won", pnl="1")]*96+[T(result="lost", pnl="-140")], d) == "daily loss limit"      # no limit on bets unless config.yaml sets one
    del free["money"]["max_loss_per_day"]; assert paper.blocked(free, [T(result="lost", pnl="-400")]*3, d) is None      # and no daily loss stop either
def test_fee(): assert fee(.5) == pytest.approx(.0175)
def test_skip_reasons():
    s = {}; paper.watch(s, C, 50080, 50000, 10, .7, .3); assert paper.explain(s, C, "main") == "biggest gap $80, needs $100" and paper.explain(s, C, "late") == "not watched"
    paper.watch(s, C, 50150, 50000, 9, .9, .1); assert paper.explain(s, C, "main") == "gap reached $150, but the multiplier was 1.2x or less"
    paper.watch(s, C, 50350, 50000, 3, .97, .03); s["stop"] = "daily loss limit"; assert paper.explain(s, C, "late") == "daily loss limit"
def test_normal_moves():
    c = copy.deepcopy(C); c["main_rule"]["min_gap_moves"] = 1      # $40 a minute, 9 minutes left: a normal move is $120
    d = lambda gap, move: decide(c, 50000+gap, 50000, 9, .7, .3, move)[0]
    assert d(121, 40) == "up" and d(119, 40) is None and d(121, 60) is None and d(121, None) is None
    s = {}; paper.watch(s, c, 50110, 50000, 9, .7, .3, 40); assert paper.explain(s, c, "main") == "gap was 0.9 normal moves, needs 1"
def test_limit_fill():
    from bot.limit import filled
    t = lambda side, yes, n: dict(taker_side=side, yes_price_dollars=str(yes), no_price_dollars=str(round(1-yes, 4)), count_fp=str(n))
    f = lambda tr, side="up", p=.61: filled(tr, side, p, 100, 16)
    assert f([t("no", .61, 100)]) == 0 and f([t("no", .61, 110)]) == 10 and f([t("no", .61, 500)]) == 16      # the queue goes first
    assert f([t("no", .60, 1)]) == 16 and f([t("no", .62, 900)]) == 0 and f([t("yes", .61, 900)]) == 0          # through us, above us, wrong side
    assert f([t("yes", .61, 900)], "down", .39) == 16 and f([t("yes", .62, 1)], "down", .39) == 16
def test_limit_pnl(tmp_path, monkeypatch):
    from bot import limit, feeds
    monkeypatch.setattr(limit, "CSV", tmp_path/"l.csv"); monkeypatch.setattr(limit, "PAGE", tmp_path/"l.md"); monkeypatch.setattr(feeds, "result", lambda t: ("no", 1))
    r = dict(ticker="X", signal_at="2026-12-26T22:00:00-07:00", rule="main", side="up", gap=1, minutes_left=9, now_contracts=10, now_cost=.8, limit_price=.79, limit_contracts=12.66, queue_ahead=5, filled=0, seconds_to_fill=60, result="", now_pnl="", limit_pnl="")
    limit.settle([r]); assert r["result"] == "lost" and r["now_pnl"] == -8.11 and r["limit_pnl"] == 0 and "| no |" in (tmp_path/"l.md").read_text()
def test_rule_tests():
    from bot import side
    up, down = lambda c: (round(10/c, 2), c), lambda c: (round(10/(1-c), 2), round(1-c, 4)); go = lambda t, rh, cb, left, c, move=20: side.pick(t, dict(robinhood=rh, coinbase=cb), 50000, left, up(c), down(c), move)
    assert go("today", 50065, 50055, 9, .75)["side"] == "up" and go("coinbase", 50065, 50055, 9, .75) is None      # a normal move is $60 here, and only Robinhood is past it
    assert go("coinbase", 50001, 49935, 9, .25)["side"] == "down" and go("coinbase", 50065, None, 9, .75) is None
    assert go("late98", 50310, 50300, 4, .98)["cost"] == .98 and go("late98", 50310, 50300, 4, .981) is None and go("today", 50310, 50300, 4, .995) is None and go("middle", 50310, 50300, 4, .97) is None
    assert go("late98", 50065, 50055, 9, .75) is None                                                                # no main rule in the 98 cent test
    assert side.switched_on({}) == [] and side.switched_on(dict(rule_tests=dict(enabled=True, coinbase_price=True, late_price_limit=False))) == ["today", "coinbase"]
def test_middle_price(monkeypatch):
    """A stuck exchange can't move it, a slow or silent one is left out, and with fewer than 5 fresh prices there is no price and no bet."""
    from bot import feeds, side; import time, types
    for k in ("_seen", "_rest", "_asking"): monkeypatch.setattr(feeds, k, {})
    now = time.time(); says = dict(kraken=50003, bitstamp=50001, gemini=49930, cryptocom=50010, bullish=50150, lmax=50002); asked = []
    def get(url, **p):
        if url == feeds.COINBASE: return dict(price="50000", time=dt.datetime.fromtimestamp(time.time(), dt.timezone.utc).isoformat())
        k = next(k for k, s in feeds.SOURCES.items() if s[1] == url); asked.append(k)
        if says[k] is None: e = requests_error(429); raise e
        return says[k]
    def requests_error(code): e = feeds.requests.HTTPError(); e.response = types.SimpleNamespace(status_code=code, headers={"Retry-After": "30"}); return e
    monkeypatch.setattr(feeds, "_get", get); monkeypatch.setattr(feeds, "SOURCES", {k: (v[0], v[1], float) for k, v in feeds.SOURCES.items()})
    p, at = feeds.middle(); assert p == 50002 and time.time()-at < 5 and len(asked) == 6
    assert feeds.middle()[0] == 50002 and len(asked) == 6      # fresh prices aren't asked for again
    feeds._seen.clear(); says["bullish"] = says["gemini"] = None; assert feeds.middle()[0] == 50002; feeds._seen.clear(); n = len(asked); feeds.middle(); assert len(asked) == n+4      # told to wait, so those two are left alone
    feeds._seen.clear(); says["kraken"] = None; assert feeds.middle() == (None, 0)
    monkeypatch.setattr(feeds, "robinhood", lambda: (50000, time.time())); monkeypatch.setattr(feeds, "book", lambda t: dict(up=[(.75, 1000)], down=[(.26, 1000)])); mk = dict(ticker="X", close_ts=time.time()+540, target=49900, move=20)
    assert [r["test"] for r in side.look(mk, ["today", "middle"])] == ["today"] and side.look(mk, ["middle"]) == []
    monkeypatch.setattr(feeds, "middle", lambda ask=True: (50002, time.time())); r = side.look(mk, ["middle"])[0]; assert (r["side"], r["btc"], r["gap"], r["cost"]) == ("up", 50002, 102, .75)
def test_rule_tests_settle(tmp_path, monkeypatch):
    from bot import side, feeds
    monkeypatch.setattr(side, "CSV", tmp_path/"r.csv"); monkeypatch.setattr(side, "PAGE", tmp_path/"r.md"); monkeypatch.setattr(feeds, "result", lambda t: ("yes", 50100))
    r = [dict(ticker="X", entered="2026-12-27T13:00:00-07:00", **side.pick(t, dict(robinhood=50310, coinbase=50300), 50000, 4, (10.31, .97), (333, .03), 20)) for t in ("late98",)]; side.settle(r)
    assert all(x["pnl"] == .29 for x in r) and "| Late trades at 98¢ or less | 1 | 100.0% |" in (tmp_path/"r.md").read_text() and "| Your rules on 27 Dec | 0 |" in (tmp_path/"r.md").read_text()
def O(**k):
    from bot import chance
    return {**chance.DEFAULTS, "enabled": True, **k}
def test_chance_choose():
    from bot import chance
    go = lambda p, gap, c, **k: chance.choose(p, gap, (12, c), (12, round(1-c, 4)), O(**k))
    assert go(.85, 50, .8)[0] == "up" and go(.85, 50, .8)[4] == pytest.approx(.85-.8-fee(.8))       # 3.9 cents after the fee
    assert go(.83, 50, .8)[0] is None and go(.83, 50, .8)[5] == "edge too small"                         # 1.9 cents after the fee
    assert go(.83, 50, .8, min_edge_cents=1)[0] == "up"
    assert go(.9, -50, .8)[0] is None                                                                       # never the side BTC isn't on
    assert go(.35, 50, .3)[5] == "too cheap" and go(.15, -50, .2)[0] == "down"
def test_chance_limits(tmp_path, monkeypatch):
    from bot import chance, real_money, strategy
    follows = ["chance"]; monkeypatch.setattr(real_money, "following", lambda: follows[0])
    monkeypatch.setattr(strategy, "ROOT", tmp_path); d = dt.date.today(); assert chance.blocked(O(), [], d) is None
    capped = O(max_loss_per_day=50); assert chance.blocked(capped, [T(result="lost", pnl="-41")], d) == "daily loss limit" and chance.blocked(capped, [T(contracts="60")], d) == "daily loss limit"
    assert chance.blocked(O(), [T(result="lost", pnl="-140")], d) is None and chance.blocked(O(), [T(result="lost", pnl="-150")], d, "chance") == "dropped too far from its best point"      # no daily stop unless config.yaml sets one
    old = lambda pnl: T(entered="2026-12-01T12:00:00-07:00", result="won", pnl=str(pnl))
    assert chance.blocked(O(), [old(100), old(-149)], d) is None and chance.blocked(O(), [old(100), old(-150)], d, "chance") == "dropped too far from its best point"
    assert chance.blocked(O(), [old(-900)], d) is None and chance.blocked(O(), [old(-900)], d, "predict") is None; follows[0] = "main"; assert chance.blocked(O(), [old(-900)], d, "chance") is None      # only the bot real bets follow stops
    (tmp_path/"STOP").touch(); assert chance.blocked(O(), [], d) == "stopped by the STOP file"
def test_chance_model():
    from bot import chance; import json
    w = json.loads(chance.MODEL.read_text())["weights"]; p = lambda z, l, m: chance.chance(z, l, m, w)
    assert abs(p(0, 10, .5)-.5) < .03 and p(1, 10, .8) > p(0, 10, .8) and p(1, 10, .8) > p(1, 10, .7) and p(3, 2, .98) > .95
def test_chance_settle(tmp_path, monkeypatch):
    from bot import chance, feeds
    for k in ("TRADES", "LOOKS", "PAGE"): monkeypatch.setattr(chance, k, tmp_path/k)
    monkeypatch.setattr(feeds, "result", lambda t: ("yes", 1) if t == "X" else (None, None))
    r = [dict(ticker="X", entered="2026-12-27T13:00:00-07:00", side="up", btc=1, target=1, gap=50, minutes_left=9, chance=.85, cost=.8, edge=.039, contracts=12.5, fee=.14, result="", settled_at="", pnl="")]
    look = lambda t: dict(ticker=t, at="", minutes_left=9, gap=50, normal_moves=1, kalshi=.8, chance=.85, result=""); left, new = chance.settle(r, [look("X"), look("Y")])
    assert new and r[0]["pnl"] == 2.36 and [x["ticker"] for x in left] == ["Y"]; chance.page(r, "", O()); t = (tmp_path/"PAGE").read_text(); assert "Too early to say: 1 of 100" in t and "**0.0225**" in t and "| 80 to 90% | 1 | 100% | 80% |" in t
def test_view_times():
    from bot import view
    assert view.close_of("KXBTC15M-26DEC271600-00") == dt.datetime(2026, 12, 27, 21, tzinfo=dt.timezone.utc).timestamp() and view.close_of("KXBTC15M-26JUL011600-00") == dt.datetime(2026, 7, 1, 20, tzinfo=dt.timezone.utc).timestamp()
def test_view_bets(tmp_path, monkeypatch):
    """Every bot's bets add up to what its own file says, and an offer nobody took is never counted as a bet."""
    from bot import view, limit, side
    (tmp_path/"data").mkdir(); monkeypatch.setattr(view, "ROOT", tmp_path); main = [dict(T(result="won", pnl="2.36", cost="0.8"), ticker="KXBTC15M-26DEC271600-00", entered="2026-12-27T13:50:00-07:00", rule="main", side="up", gap="80", minutes_left="10")]
    monkeypatch.setattr(ledger, "read", lambda p=None: {"limit_test.csv": rest, "rule_tests.csv": tests}.get(p.name, []) if p else main)
    base = dict(ticker="KXBTC15M-26DEC271600-00", signal_at="2026-12-27T13:50:00-07:00", rule="main", side="up", gap="80", minutes_left="10", limit_price="0.79", limit_contracts="12.6", now_pnl="2.36")
    rest = [dict(base, filled="0", seconds_to_fill="60", result="won", limit_pnl="0"), dict(base, filled="12.6", seconds_to_fill="5", result="won", limit_pnl="2.65"), dict(base, filled="0", seconds_to_fill="", result="", limit_pnl="", now_pnl="")]
    tests = [dict(main[0], test="today"), dict(main[0], test="coinbase", result="", pnl="")]
    b, versus, known = view.bets(); by = lambda k: [x["result"] for x in b if x["bot"] == k]
    assert by("main") == ["won"] and by("limit") == ["not filled", "won", "waiting"] and by("coinbase") == ["open"] and sum(x["pnl"] for x in b if x["bot"] == "limit") == pytest.approx(.265, abs=.002) and known["limit"]["now"] == pytest.approx(10.265, abs=.002) and known["main"]["added"] == 0
    assert versus["limit"] == "Buying at once on the same signals: +$0.47" and versus["coinbase"] == "Same rules on Robinhood's price: +$0.29"
def test_view_only_answers_this_computer():
    from bot import view; import http.client, threading
    s = view.Server(("127.0.0.1", 0), view.Handler); threading.Thread(target=s.serve_forever, daemon=True).start()
    def ask(path, host="localhost"): c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=5); c.request("GET", path, headers={"Host": host}); return c.getresponse().status
    assert ask("/") == 200 and ask("/", "evil.example") == 403 and ask("/../config.yaml") == 404 and ask("/market?ticker=../../x") == 404; s.shutdown()
def test_view_signal_matches_the_bot():
    """The page only says buy when the main bot's own decision and safety checks would, and its three checks explain every answer."""
    from bot import view; import random; random.seed(1); cfg = load_config(); cfg["money"]["dollars_per_trade"] = 10; seen = {}
    for _ in range(6000):
        left, gap, up, move = random.uniform(0, 15), random.choice([random.uniform(-150, 150), random.uniform(-600, 600)]), round(random.uniform(.03, .97), 2), random.uniform(5, 60); age, wide = random.choice([1, 1, 1, 9]), random.choice([.01, .01, .01, .06])
        b = dict(up=[(up, 1000)], down=[(round(1-up+wide, 4), 1000)]) if up > wide+.01 else dict(up=[(up, 1000)], down=[]); now = 1e9; m = dict(target=50000, close=now+left*60, move=move)
        s = view.signal(cfg, m, 50000+gap+cfg["price"]["robinhood_offset"], age, b, now); (nu, cu), (nd, cd) = paper.fill(b["up"], 10), paper.fill(b["down"], 10)
        safe = age <= cfg["safety"]["max_quote_age_seconds"] and b["down"] and b["up"][0][0]+b["down"][0][0]-1 <= cfg["safety"]["max_spread"]; side = decide(cfg, 50000+gap+cfg["price"]["robinhood_offset"], 50000, left, cu, cd, move)[0] if safe else None
        assert (s["state"] == "buy") == bool(side) and (not side or s["side"] == side); seen[s["state"]] = seen.get(s["state"], 0)+1
        if side: assert s["gap_ok"] and s["price_ok"] and s["opens"] <= now <= s["closes"]
        if s["state"] == "wait": assert s["problem"] or not (s["gap_ok"] and s["price_ok"])
    assert set(seen) == {"buy", "wait", "soon", "over"} and seen["buy"] > 100
    assert view.signal(cfg, dict(target=50000, close=1e9+600, move=20), 50300, 1, dict(up=[(.7, 1000)], down=[(.31, 1000)]), 1e9, "The STOP file is on")["state"] == "wait"
def test_view_fills_only_coinbase(monkeypatch):
    """After a break, Coinbase's real minute prices fill the hole. Robinhood's line is left with a gap instead of a made-up price."""
    from bot import view, feeds
    monkeypatch.setattr(feeds, "coinbase", lambda: (50010, 0)); asked = []; monkeypatch.setattr(view, "candles", lambda a, b: asked.append((a, b)) or [[700, 50001.0], [760, 50002.0]])
    m = dict(close=1540, path=[[650, 50020]], coinbase=[[650, 50000]]); view.track(m, 800); assert m["coinbase"] == [[650, 50000], [700, 50001.0], [760, 50002.0], [800, 50010]] and m["path"] == [[650, 50020]]
    view.track(m, 802); assert len(asked) == 1 and m["coinbase"][-1] == [802, 50010]
def test_kalshi_line(monkeypatch):
    from bot import view, feeds; asked = []
    monkeypatch.setattr(feeds, "_get", lambda url, **p: asked.append(url) or dict(live_data=dict(details=dict(timeseries=[dict(t=1000*t, v=50000+t/3) for t in range(90, 111)]))))
    m = dict(ticker="KXBTC15M-26DEC272200-00", close=1000); view.track_kalshi(m); assert asked[0].endswith("/live_data/events/KXBTC15M-26DEC272200") and [p[0] for p in m["kalshi"]] == [100, 103, 106, 109, 110] and m["kalshi"][-1][1] == 50036.67
def test_kalshis_exchanges(monkeypatch, tmp_path):
    """Each exchange's answer is read as the middle of its best buy and sell offers, a hole is filled only with its own history, and a restart keeps the lines."""
    from bot import view, feeds
    says = dict(kraken=dict(result=dict(X=dict(a=["102", "1"], b=["100", "1"]))), bitstamp=dict(bid="100", ask="102"), gemini=dict(bid="100", ask="102"), cryptocom=dict(result=dict(data=[dict(b="100", k="102")])),
                bullish=dict(bids=[dict(price="100")], asks=[dict(price="102")]), lmax=dict(bids=[dict(price="100")], asks=[dict(price="102")]))
    for k, j in says.items(): monkeypatch.setattr(feeds, "_get", lambda url, j=j, **p: j); assert feeds.source(k) == 101
    asked = []; monkeypatch.setattr(feeds, "source_history", lambda k, a, b: asked.append((k, a, b)) or ([] if k == "lmax" else [[160.0, 99.0]])); monkeypatch.setattr(view, "LINES", tmp_path/"l.json")
    o = dict(ticker="T", target=100, close_ts=1000); m = view.new_market(o); view.add_price(m, "kraken", 101, 250); view.add_price(m, "kraken", 102, 252); view.add_price(m, "lmax", 103, 250)
    assert m["sources"]["kraken"] == [[160.0, 99.0], [250, 101], [252, 102]] and m["sources"]["lmax"] == [[250, 103]] and len(asked) == 2 and m["sources"]["gemini"] == []
    m["path"] = [[250, 104]]; view.keep_lines(m); again = view.new_market(o); assert again["sources"] == m["sources"] and again["path"] == m["path"] and view.new_market(dict(o, ticker="U"))["path"] == []
def test_polymarkets_price(monkeypatch, tmp_path):
    """A repeated picture counts once and at the time it was made, a minute's price belongs to its end, holes are filled from its own history, and a restart keeps both lines."""
    from bot import view, feeds; import types
    close = 1798662600; now = [close-880.0]; monkeypatch.setattr(feeds.time, "time", lambda: now[0]); monkeypatch.setattr(view, "LINES", tmp_path/"l.json"); assert feeds.poly_slug(close) == "cpc-btc-updown-15m-2026-12-30-2015z"
    says = dict(bbo=None, history=[]); asked = []
    def get(url, params=None, timeout=0):
        asked.append(url); x = says["bbo"] if url.endswith("/bbo") else dict(history=says["history"]); code = 404 if x is None else 200
        return types.SimpleNamespace(status_code=code, headers=(says.get("head") or {}), json=lambda: x, raise_for_status=lambda: None)
    monkeypatch.setattr(feeds._s, "get", get); m = view.new_market(dict(ticker="T", target=1, close_ts=close)); view.add_poly(m); assert m["poly"] == [] and len(asked) == 1
    now[0] = close-770; says["history"] = [dict(timestamp=close-960+60*i, longPrice=round(.4+i/100, 2), shortPrice=.61) for i in range(4)]; view.add_poly(m); assert m["poly"] == [[close-840, .41, .61], [close-780, .42, .61]]      # the one from before the start and the unfinished minute are left out
    says.update(bbo=dict(marketData=dict(bestBid=dict(value="0.44"), bestAsk=dict(value="0.45"))), head={"Last-Modified": "Wed, 30 Dec 2026 20:17:20 GMT"}); now[0] = close-750; view.add_poly(m); view.add_poly(m); assert m["poly"][-1] == [close-760, .45, .56] and len(m["poly"]) == 3
    says["bbo"]["marketData"]["bestAsk"] = None; says["head"] = {"Last-Modified": "Wed, 30 Dec 2026 20:17:50 GMT"}; view.add_poly(m); assert m["poly"][-1] == [close-730, None, .56]
    m["odds"] = [[close-700, .5, .51]]; view.keep_lines(m); again = view.new_market(dict(ticker="T", target=1, close_ts=close)); assert again["poly"] == m["poly"] and again["odds"] == m["odds"]
    says["head"] = {"Last-Modified": "Wed, 30 Dec 2026 19:00:00 GMT"}; says["history"] = []; fresh = view.new_market(dict(ticker="U", target=1, close_ts=close)); view.add_poly(fresh); assert fresh["poly"] == []
def test_stuck_exchange(monkeypatch):
    """An exchange that keeps sending an old price is left out until it moves again. Standing still in a quiet market is fine."""
    from bot import view, feeds; t = [1000.0]
    for k in ("_seen", "_rest", "_same"): monkeypatch.setattr(feeds, k, {})
    monkeypatch.setattr(feeds.time, "time", lambda: t[0]); ans = dict(bids=[dict(price="100")], asks=[dict(price="102")]); monkeypatch.setattr(feeds, "_get", lambda url, **p: ans)
    def at(when, coinbase): t[0] = when; feeds._seen["coinbase"] = coinbase, when; return feeds.source("bullish")
    assert at(1000, 500) == at(1040, 540) == at(1100, 520) == 101      # not long enough, then hardly moved
    with pytest.raises(feeds.Stuck): at(1110, 535)
    assert "bullish" not in feeds._seen
    ans["bids"][0]["price"] = "104"; assert at(1112, 535) == 103 and at(1150, 535) == 103 and feeds._seen["bullish"][0] == 103
    ans["timestamp"] = "1140000"
    with pytest.raises(feeds.Stuck): at(1160, 535)
    ans["timestamp"] = "1158000"; assert at(1160, 535) == 103
    m = dict(sources=dict(bullish=[[1, 5], [2, 6], [3, 7], [4, 7], [5, 7]])); view.cut_flat(m, "bullish"); assert m["sources"]["bullish"] == [[1, 5], [2, 6], [3, 7]]; view.cut_flat(m, "bullish"); assert len(m["sources"]["bullish"]) == 3
def test_eager_setting():
    """Unreadable or odd settings count as Normal, and only a real bot and setting can be saved."""
    assert set(eager.levels().values()) == {2}; eager.save("main", 4); assert eager.levels() == dict(main=4, chance=2, coinbase=2, limit=2, dip=2, middle=2) and eager.name("main") == "Very eager" and eager.name("today") == "Normal"
    for bot, level in (("main", 5), ("main", -1), ("main", True), ("main", "4"), ("main", 1.0), ("today", 3), ("../x", 3)):
        with pytest.raises(ValueError): eager.save(bot, level)
    for bad in ("[1]", "{", "3", '{"main": 9, "limit": "4", "chance": 1}'): eager.FILE.write_text(bad); assert eager.levels()["main"] == 2 and eager.levels()["limit"] == 2
    assert eager.levels()["chance"] == 1 and set(eager.save("all", 0).values()) == {0}
def test_eager_moves_only_the_gap():
    c = copy.deepcopy(C); c["main_rule"].update(min_gap_dollars=100, min_gap_moves=1); before = copy.deepcopy(c); d = lambda gap, left=10, up=.7: decide(eager.rules(c, "main"), 50000+gap, 50000, left, up, round(1-up, 2), 20)[0]      # a normal move is $63
    assert d(99) is None and d(101) == "up" and d(290, 4, .97) is None
    eager.save("main", 4); assert d(51) == "up" and d(49) is None and d(151, 4, .97) == "up" and d(149, 4, .97) is None and d(400, 7) is None and d(400, 10, .84) is None      # the time and price limits stay
    eager.save("main", 0); assert d(149) is None and d(151) == "up" and c == before
def test_eager_reaches_every_bot(monkeypatch):
    from bot import side, chance, limit, feeds
    p = lambda t, gap, left=9, c=.75: side.pick(t, dict(robinhood=50000+gap, coinbase=50000+gap), 50000, left, (13, c), (13, round(1-c, 4)), 20); assert p("coinbase", 45) is None
    eager.save("coinbase", 3); r = p("coinbase", 46); assert r["eager"] == "Eager" and r["need"] == 45 and p("coinbase", 44) is None and p("today", 46) is None and p("today", 61)["eager"] == "Normal"      # the yardstick never moves
    eager.save("coinbase", 4); assert p("coinbase", 151, 4, .97) is None and p("coinbase", 31)["need"] == 30
    assert eager.edge(O())["min_edge_cents"] == 2; eager.save("chance", 4); assert eager.edge(O())["min_edge_cents"] == 1; eager.save("chance", 0); assert eager.edge(O())["min_edge_cents"] == 3
    monkeypatch.setattr(feeds, "robinhood", lambda: (50046, __import__("time").time())); monkeypatch.setattr(feeds, "book", lambda t: dict(up=[(.75, 1000)], down=[(.26, 1000)])); mk = dict(ticker="X", close_ts=__import__("time").time()+540, target=50000, move=20)
    assert limit.signal(eager.rules(limit.test_config(C), "limit"), mk) is None; eager.save("limit", 3); r = limit.signal(eager.rules(limit.test_config(C), "limit"), mk); assert r["eager"] == "Eager" and r["limit_price"] == .74
def test_page_agrees_with_every_bot(monkeypatch, tmp_path):
    """The page shows a green check on everything exactly when that bot would buy, at every setting."""
    from bot import view, side, limit, chance, strategy; import random; random.seed(2); cfg = load_config(); cfg["money"]["dollars_per_trade"] = 10; monkeypatch.setattr(ledger, "read", lambda p=None: []); monkeypatch.setattr(strategy, "ROOT", tmp_path); seen = {}
    for n in range(2500):
        if n % 50 == 0: [eager.save(k, random.randrange(5)) for k in eager.BOTS]
        left, gap, up, move = random.uniform(.2, 15), random.choice([random.uniform(-150, 150), random.uniform(-600, 600)]), round(random.uniform(.03, .97), 3), random.uniform(5, 60); rh, cb, md = 50000+gap, 50000+gap-random.uniform(0, 12), 50000+gap-random.uniform(0, 12)
        b = dict(up=[(up, 5000)], down=[(round(1.01-up, 4), 5000)]); now = 1e9; m = dict(ticker="X", target=50000, close=now+left*60, move=move); s = view.signals(cfg, m, (rh, 1), (cb, 1), b, now, (md, 1)); u, d = paper.fill(b["up"], 10), paper.fill(b["down"], 10)
        o = eager.edge(chance.settings(cfg)); z = strategy.moves(cb-50000, move, left)*(1 if cb > 50000 else -1); mid = (up+1-b["down"][0][0])/2
        bots = dict(main=decide(eager.rules(cfg, "main"), rh, 50000, left, u[1], d[1], move)[0], limit=decide(eager.rules(limit.test_config(cfg), "limit"), rh, 50000, left, u[1], d[1], move)[0], chance=chance.choose(chance.chance(z, left, mid, chance.weights()), cb-50000, u, d, o)[0] if .75 <= left <= 14 else None)
        for t in ("coinbase", "middle"): r = side.pick(t, dict(robinhood=rh, coinbase=cb, middle=md), 50000, left, u, d, move); bots[t] = r and r["side"]
        for k, buys in bots.items(): assert (s[k]["state"] == "buy") == bool(buys) and (not buys or s[k]["side"] == buys), (k, left, gap, up, move); seen[k] = seen.get(k, 0)+bool(buys)
    assert min(seen.values()) >= 15, seen
def test_hidden_bots_keep_running_and_real_bets_stay_in_sight(monkeypatch):
    from bot import real_money, view
    assert view.hidden({}) == view.hidden(dict(hidden_bots=None)) == set()
    monkeypatch.setattr(real_money, "following", lambda: "dip"); cfg = dict(load_config(), hidden_bots=["main", "dip", "every"]); assert view.hidden(cfg) == {"every"}
    was = [b["on"] for b in view.state()["bots"]]; monkeypatch.setattr(view, "load_config", lambda: cfg); now = view.state()["bots"]
    assert len(now) == len(view.BOTS) and [b["key"] for b in now if b["hidden"]] == ["every"] and [b["on"] for b in now] == was
def test_accounts_grow_and_get_topped_up():
    """Each bet is 10% of what the account held when it was made, and a top-up never counts as profit."""
    from bot import accounts
    o = accounts.settings({}); assert o == dict(start=10, share=.1); bet = lambda at, end, pnl, **k: dict(dict(at=at, end=end, pnl=pnl, paid=10), **k)
    scale, a = accounts.replay([bet(0, 5, 100), bet(6, 9, 10), bet(10, None, 0)], o); assert scale == pytest.approx([.1, .2, .22]) and a == dict(now=22, added=0, profit=12, bet=2.2)      # wins make the next bets bigger
    scale, a = accounts.replay([bet(0, 5, -10), bet(6, 9, -10), bet(10, 12, 5)], o); assert scale == pytest.approx([.1]*3) and a["now"] == 10.5 and a["added"] == 2 and a["profit"] == -1.5      # back to $10 after each loss
    assert accounts.replay([bet(0, 5, 100), bet(3, 9, 10)], o)[0] == pytest.approx([.1, .1])      # the first wasn't over yet
    pair = [bet(0, 5, -5, paid=5, part=.5), bet(1, 5, 5, paid=5, part=.5)]; assert accounts.replay(pair, o) == ([.1, .1], dict(now=10, added=0, profit=0, bet=1))      # two halves that end together
    assert accounts.replay([bet(6, 9, 10), bet(0, 5, 100)], o)[0] == pytest.approx([.2, .1]) and accounts.settings(dict(bot_accounts=dict(start_dollars=50, bet_percent=5))) == dict(start=50, share=.05)
def test_only_this_page_can_move_a_slider():
    from bot import view; import http.client, json, threading
    s = view.Server(("127.0.0.1", 0), view.Handler); threading.Thread(target=s.serve_forever, daemon=True).start(); here = f"localhost:{s.server_port}"
    def send(body, path="/eager", **h): c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=5); c.request("POST", path, body=body if isinstance(body, str) else json.dumps(body), headers={"Host": here, "X-Bots": "1", "Origin": "http://"+here, **{k.replace("_", "-"): v for k, v in h.items()}}); return c.getresponse().status
    ok = dict(bot="main", level=3)
    assert send(ok, Origin="https://evil.example") == 403 and send(ok, X_Bots="") == 403 and send(ok, Host="evil.example") == 403 and send(ok, "/state") == 400 and send("x"*300) == 400 and send("{") == 400 and send(dict(bot="main", level=9)) == 400 and send([1]) == 400
    assert eager.levels()["main"] == 2 and send(ok) == 200 and eager.levels()["main"] == 3; s.shutdown()
def test_other_devices_can_look_but_not_touch(monkeypatch):
    from bot import view; import http.client, json, threading
    on = [True]; monkeypatch.setattr(view, "sharing", lambda: on[0]); monkeypatch.setattr(view, "names", lambda: ("192.168.1.5", "My-Mac.local"))
    s = view.Server(("127.0.0.1", 0), view.Guest); threading.Thread(target=s.serve_forever, daemon=True).start()
    def ask(path, host="192.168.1.5:8777", how="GET", body=None): c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=5); c.request(how, path, body=body, headers={"Host": host, "X-Bots": "1"}); r = c.getresponse(); return r.status, r.read()
    assert ask("/")[0] == 200 and ask("/", "my-mac.local:8777")[0] == 200 and ask("/", "evil.example")[0] == 403 and json.loads(ask("/state")[1])["look_only"] is True
    for host in ("192.168.1.5:8777", "localhost"): assert ask("/eager", host, "POST", json.dumps(dict(bot="main", level=4)))[0] == 403
    assert eager.levels()["main"] == 2; on[0] = False; assert ask("/")[0] == 403 and ask("/state")[0] == 403      # switched off in config.yaml
    on[0] = True; monkeypatch.setattr(view.Guest, "address_string", lambda self: ""); g = view.Guest.__new__(view.Guest); g.headers = {"Host": "192.168.1.5"}
    for client, may in (("192.168.1.9", True), ("10.0.0.4", True), ("100.101.102.103", True), ("8.8.8.8", False)): g.client_address = (client, 1); assert g.local() is may, client
    s.shutdown()
def test_results_split_by_setting():
    rows = [T(result="won", pnl="2"), T(result="lost", pnl="-8", eager="Eager"), T(result="", eager="Eager")]; t = "\n".join(eager.table(rows)); assert "| Normal | 1 | 100% | +$2.00 |" in t and "| Eager | 1 | 0% | -$8.00 |" in t and eager.table(rows[:1]) == []
def test_chance_looks_survive_a_restart(tmp_path, monkeypatch):
    from bot import chance
    monkeypatch.setattr(chance, "WAITING", tmp_path/"w.json"); assert chance.waiting() == []; (tmp_path/"w.json").write_text('[{"ticker": "X", "minutes_left": 8.9}]'); assert chance.waiting()[0]["ticker"] == "X"
def live_market(now=1e9, left=8.0, drift=0.0, **k):      # a made-up market with 90 quiet minutes behind it
    pts = [[now-60*j, 50000+drift*(90-j)+5*(-1)**j] for j in range(90, -1, -1)]; price = pts[-1][1]
    return dict(dict(ticker="KXBTC15M-26DEC272300-00", target=50000, close=now+60*left, move=20, coinbase=pts[-7:], minutes=[[t, p, 1.0] for t, p in pts[:-7]], middle=[[now, price]], mids=[], tape=[[now-5, 1, .5]], sources={}, events=[], ai=None, ai_line=[], ai_seen=[]), **k)
BOOK = lambda up: dict(up=[(up, 9000)], down=[(round(1.01-up, 4), 9000)])
def ai_rows(n, truth, looks=4):      # finished looks where the market really follows `truth`, and the starting knowledge knows nothing about it
    import random, math; from bot import ai; random.seed(5); out = []
    for i in range(n):
        f = {k: random.uniform(-1.5, 1.5) for k in ai.FULL}; f["q"] = f["zz"]; p = 1/(1+math.exp(-truth(f))); won = random.random() < p
        for j in range(looks): c = ai.chance(ai.spread_out(f, ai.FULL, 10-j), ai.model()[0]["full"][0]); out.append(dict(ticker=f"KXBTC15M-26DEC27{i%24:02}{i%60:02}-{i}", at="2026-12-27T20:00:00-07:00", minutes_left=10-j-.01, btc=1, target=1, gap=0, chance=c, used="starting", starting=c, learned=c, without_kalshi=c, kalshi=.5, up_cost=.5, down_cost=.5, **f, result="yes" if won else "no"))
    return out
def test_ai_follows_the_market():
    from bot import ai
    up, f = ai.suggest(live_market(drift=2), BOOK(.9), 1e9); assert up["call"] == "up" and up["sure"] > .8 and f["zz"] > 2 and abs(up["worth"]-100*(up["sure"]-.9-fee(.9))) < .1
    down, _ = ai.suggest(live_market(drift=-2), BOOK(.1), 1e9); assert down["call"] == "down" and down["up"] < .2 and down["cost"] == .91
    flat, _ = ai.suggest(live_market(), BOOK(.505), 1e9); assert flat["call"] == "" and .5 <= flat["sure"] < .55      # too close to call
    assert {r["name"]: r["dir"] for r in up["readings"]}["Past hour"] == 1 and {r["name"]: r["dir"] for r in down["readings"]}["Distance"] == -1
    assert "too far apart" in ai.suggest(live_market(), dict(up=[(.7, 1)], down=[(.6, 1)]), 1e9)[0]["problem"] and ai.suggest(live_market(), dict(up=[], down=[]), 1e9)[0]["problem"] and ai.suggest(live_market(minutes=[]), BOOK(.5), 1e9)[0]["problem"] == "Collecting prices"
    assert ai.kalshi_mid(dict(up=[], down=[(.01, 5)])) == .995      # nobody sells Up: it's nearly certain
def test_ai_knows_the_last_minute_is_an_average():
    from bot import ai
    assert ai.heading(100, [[0, 1]], 2, 60) == 100 and abs(ai.sd(20, 1.0)-ai.sd(20, .9999)) < .01 and ai.sd(20, .2) < ai.sd(20, .5) < ai.sd(20, 1) < ai.sd(20, 8)
    assert ai.heading(200, [[930, 50], [945, 100], [990, 100]], .1, 1000) == pytest.approx(110)      # nine tenths of the average is already in
def test_ai_writes_each_minute_once(tmp_path):
    from bot import ai, view
    m = live_market(left=8.0); [ai.watch(m, BOOK(.52), 1e9+s) for s in (1, 4, 7)]; w = ai.waiting(); assert len(w["looks"]) == 1 and w["looks"][0]["result"] == "" and set(w["looks"][0]) == set(ai.COLS) and m["ai_seen"] == [8] and len(m["ai_line"]) in (2, 3)
    ai.watch(m, BOOK(.52), 1e9+30); assert len(ai.waiting()["looks"]) == 1      # between minutes it only updates the page
    assert view.new_market(dict(ticker=m["ticker"], target=1, close_ts=1e9))["ai_seen"] == [8]      # and a restart doesn't write it twice
def test_ai_indicators():
    from bot import ai
    m = live_market(tape=[]); f = dict(price=50010, newhi=0, r1n=.1, r5n=.2, ema=0, mid=.5, flow=0, size=0); go = lambda now, was=f: ai.shown(m, {**f, **now}, was and {**f, **was}); assert go({}) == []
    assert go(dict(price=49990)) == [("cross", -1)] and go(dict(price=49996)) == [] and go(dict(price=49990), None) == [] and go(dict(newhi=1)) == [("high", 1)] and go(dict(newhi=1), dict(newhi=1)) == []
    assert go(dict(r1n=-2.1)) == [("fast", -1)] and go(dict(r5n=1.6)) == [("run", 1)] and go(dict(r5n=1.6), dict(r5n=1.7)) == [] and go(dict(ema=-.2)) == [("turn", -1)] and go(dict(mid=.71)) == [("crowd", 1)] and go(dict(flow=-.9, size=2)) == [("flow", -1)] and go(dict(flow=-.9, size=1)) == []
    assert set(ai.KINDS) == {"cross", "high", "fast", "run", "turn", "crowd", "flow"}
def test_ai_settles_and_learns_once(monkeypatch):
    from bot import ai, feeds
    look = {**ai_rows(1, lambda f: 0, 1)[0], "result": ""}; sign = dict(ticker=look["ticker"], at="x", minutes_left=9, indicator="fast", side="up", btc=1, kalshi=.6, result=""); other = {**look, "ticker": "OPEN"}; ai.keep(dict(looks=[look, other], signs=[sign])); monkeypatch.setattr(feeds, "result", lambda t: ("yes", 1) if t != "OPEN" else (None, None))
    assert ai.settle() and not ai.settle(); rows, signs = ledger.read(ai.LOG), ledger.read(ai.SIGNS); assert [r["result"] for r in rows] == ["yes"] and signs[0]["result"] == "yes" and [r["ticker"] for r in ai.waiting()["looks"]] == ["OPEN"]
    ai.keep(dict(looks=[look], signs=[sign])); ai.settle(); assert len(ledger.read(ai.LOG)) == 1 and len(ledger.read(ai.SIGNS)) == 1      # never counted twice
    s = ai.learn()["summary"]; assert s["markets"] == 1 and [i["right"] for i in s["indicators"] if i["kind"] == "fast"] == [1] and s["log"][0]["signs"][0]["name"] == "Fast jump"; ai.page(s); assert "Fast jump" in ai.PAGE.read_text() and "Too early" in ai.PAGE.read_text()
    ai.WAITING.write_text("{broken"); assert ai.waiting() == dict(looks=[], signs=[])
def test_ai_learns_what_works():
    from bot import ai
    truth = lambda f: f["q"]+1.2*f["flow"]; rows = ai_rows(1500, truth); z = ai.learn(rows); i = 1+2*ai.OWN.index("flow")+1; w = z["full"]; assert w[i]+w[i+1]*.85 > .35 and z["start"]["full"][i] == 0      # it finds a signal it was never taught
    new = ai_rows(400, truth); miss = lambda w: sum((ai.chance(ai.spread_out(r, ai.FULL, r["minutes_left"]), w)-(r["result"] == "yes"))**2 for r in new); assert miss(z["full"]) < miss(z["start"]["full"])
    nothing = ai.learn(ai_rows(300, lambda f: f["q"])); assert abs(nothing["full"][i]) < .25      # and doesn't get carried away by noise
def test_ai_only_uses_learning_that_helps():
    from bot import ai
    rows = ai_rows(30, lambda f: f["q"]); [r.update(learned=1-r["chance"] if abs(r["chance"]-.5) > .01 else r["chance"]) for r in rows]; flip = ai.learn(rows); better = [dict(r, learned=float(r["result"] == "yes")) for r in rows]
    assert ai.learn(better)["use"] == "learned" and ai.learn([dict(r, learned=1-float(r["result"] == "yes")) for r in rows])["use"] == "starting" and ai.learn([])["use"] == "starting"
def test_finished_markets_keep_their_prices(tmp_path, monkeypatch):
    from bot import view; import gzip, json
    monkeypatch.setattr(view, "LINES", tmp_path/"l.json"); o = dict(ticker="A", target=100, close_ts=1000); m = view.new_market(o); m["sources"]["kraken"] = [[250, 101]]; m["kalshi"] = [[250, 100.5]]; view.keep_lines(m)
    view.new_market(o); assert not (tmp_path/"prices").exists()      # a restart in the same market isn't the end of it
    view.new_market(dict(o, ticker="B")); x = json.load(gzip.open(tmp_path/"prices"/"A.json.gz")); assert x["sources"]["kraken"] == [[250, 101]] and x["kalshi"] == [[250, 100.5]] and (x["target"], x["close"]) == (100, 1000)
def test_minute_prices_are_asked_for_fresh(monkeypatch):
    """Coinbase repeats an old answer for 5 minutes unless each minute's question is a new one, and the Solo bot can't look without the latest minute."""
    from bot import feeds; asked = []; clock = [1200.0]; monkeypatch.setattr(feeds.time, "time", lambda: clock[0]); monkeypatch.setattr(feeds, "_get", lambda url, **p: asked.append(p) or [[1140, 0, 0, 0, 50, 1], [1080, 0, 0, 0, 49, 1]])
    assert feeds.minutes() == [[1140, 49, 1], [1200, 50, 1]]; clock[0] = 1259; feeds.minutes(); clock[0] = 1260; feeds.minutes(); assert asked[0] == asked[1] != asked[2] and asked[0]["end"] == 1260 and (asked[0]["end"]-asked[0]["start"])/60 < 300
def test_a_far_off_exchange_stays_out_of_the_shown_average():
    from bot import view
    L = lambda v: [[100, v], [110, v]]; m = dict(close=1000, coinbase=L(50000), sources=dict(a=L(50010), b=L(50020), c=L(49990), d=L(50000), e=L(50040), gemini=L(49700)))
    whole, mid, shown = view.average(m, 110); assert whole[-1][1] == 49965.71 and mid[-1][1] == 50000 and shown[-1][1] == 50010 and len(whole) == len(shown)
def test_where_the_line_may_end():
    from bot import ai
    a = ai.ahead(50100, 50000, .7, 100); assert a["end"] == 50075 and a["low"] < a["price"] < a["high"] and round(a["high"]-a["low"]) == 256      # it never leans more than a quarter of a normal move
    assert ai.ahead(50000, 50000, .55, 100)["end"] == 50012.57 and ai.ahead(50000, 50000, 1, 100)["end"] == 50025 and ai.ahead(50000, 50000, .5, 0)["low"] == 50000
def test_the_sell_line_on_the_page_matches_the_real_rule():
    import random
    from bot import stops
    R = random.Random(1)
    for _ in range(3000):
        first = R.randint(4, 11); looks = [[k-R.uniform(0, .02), R.uniform(-50, 300), 0] for k in range(first, R.randint(1, first-1), -1)]; left = round(looks[-1][0])-1
        if left < 1: continue
        lead = R.uniform(-60, 200); move = R.choice([None, 20, 60]); far = stops.line(looks, left, move); ahead = [lead/(move*left**.5)] if move else []
        if abs(lead-far) > 1e-6: assert ("near" in stops.judge(looks+[[left, lead, 0]+ahead])) == (lead < far)
    assert stops.line([], 5) == 0      # before the first check it only sells past the target
def test_trend_lines():
    from bot import trend; close = 1.8e9//900*900+900; now = close-420+30; n0 = int(now//60*60); rows = [(n0-60*i, 100-i-1, 100-i+2, 100-i, 2) for i in range(90)][::-1]      # up $1 a minute
    a = trend.lines(rows, close, 101, now); assert a["high"] == 102 and a["low"] == 100-60-1 and a["vwap_from"] % 86400 == 0
    assert a["fast"][-1] == [now, pytest.approx((sum(99-i for i in range(9))+(101-91)*.5)/9, abs=.01)] and a["slow"][-1][1] == pytest.approx((sum(99-i for i in range(21))+(101-79)*.5)/21, abs=.01)      # half of the minute still going
    t = close-900+120; i = (n0-(t-60))/60; assert a["fast"][2] == [t, pytest.approx(100-i-4)] and a["slow"][2][1] == pytest.approx(100-i-10) and len(a["fast"]) == 10 and a["fast"][0][0] == close-900
    r = [x for x in rows if x[0] >= trend.day(now)]; assert a["vwap"][-1][1] == pytest.approx(sum((x[1]+x[2]+x[3])/3 for x in r)/len(r), abs=.01)
    heavy = trend.lines(rows[:-1]+[(n0, 499, 501, 500, 1e6)], close, 101, now); assert heavy["vwap"][-1][1] > 490 and heavy["vwap"][-2][1] < 100      # where the trading was counts more
    assert trend.lines(rows[:-5], close, 101, now) is None and trend.lines([], close, 101, now) is None and trend.lines(rows, close, None, now) is None and trend.known(None, now) is None
def test_trend_candles(monkeypatch):
    from bot import trend; asked = []; now = 1.8e9//86400*86400+70000.5; monkeypatch.setattr(trend, "_rows", {})
    def get(url, granularity, start, end): asked.append((start, end)); return [[t, 1, 3, 2, 2, 5] for t in range(int(start)//60*60, int(end)+1, 60) if t <= now][::-1]
    monkeypatch.setattr(trend.feeds, "_get", get); trend.load(now); assert min(trend._rows) == int((now-86400)//60*60) and max(trend._rows) == now//60*60 and len(trend._rows) == 1441 and all(b-a <= 300*60 for a, b in asked)
    asked.clear(); now += 60; trend.load(now); assert len(asked) == 1 and max(trend._rows) == now//60*60; now = trend.day(now)+86400+30; trend.load(now); assert min(trend._rows) == int((now-86400)//60*60) and len(trend._rows) == 1441      # just after midnight it still has the day before
def test_ceilings_and_floors():
    from bot import trend
    def see(closes): return trend.levels([(60*i, c-1, c+1, c, 1) for i, c in enumerate(closes)])
    up, dn = [100+i for i in range(12)], [110-i for i in range(1, 11)]; assert see(up+dn[:9]) == ([], []) and see(up+dn) == ([[660, 112]], [])      # it needs 10 minutes after the turn
    hill = up+dn; assert see(hill+[101+i for i in range(12)])[1] == [[1260, 99]] and see(hill+[112]) == ([[660, 112]], []) and see(hill+[112.5]) == ([], [])      # a close at the line keeps it, one past it doesn't
    spike = [(60*i, c-1, c+1, c, 1) for i, c in enumerate(hill)]+[(60*22, 99, 120, 101, 1)]; assert trend.levels(spike)[0] == [[660, 112]]      # a wick past it isn't a close
    many = [v for k in range(5) for v in [200-3*k-abs(i-12) for i in range(24)]]; a = see(many)[0]; assert len(a) == 3 and [p for _, p in a] == [195, 192, 189] and a == sorted(a)      # only the newest three
    flat = see([100]*40); assert flat == ([], []) and see([]) == ([], [])
def test_watching_for_a_sale():
    import json
    from bot import stops
    t = dict(ticker="A", side="up", target="50000", entered="2026-12-31T13:50:10-07:00", result=""); T = stops.feeds.iso(t["entered"])-10; close = T+600; r = dict(looks="[]"); see = lambda now, btc, r=r, **k: stops.watching({**t, **k}, r, 40, btc, now, now, close)
    w = see(T+15, 50100); assert w["state"] == "hold" and w["line"] == 50000 and w["check"] == T+60      # the first check waits for half a minute and the next full minute
    r = dict(looks=json.dumps([[9, 100, 0]])); w = see(T+62, 50100, r); assert w["check"] == T+120 and w["line"] == 50050 and w["room"] == 50 and w["state"] == "hold"
    assert see(T+100, 50060, r)["state"] == "near" and see(T+100, 50040, r)["state"] == "past" and see(T+121, 50040, r)["check"] == T+120 and see(T+150, 50040, r)["check"] == T+180
    d = see(T+62, 49900, r, side="down"); assert d["line"] == 49950 and d["room"] == 50 and stops.watching(t, r, 40, 50100, T, T+62, close)["state"] == "blind"
    assert see(T+545, 50100, r)["state"] == "hold" and see(T+570, 50100, r)["state"] == "done" and see(T+62, 50100, r, result="sold") is None and stops.watching(None, None, 40, 1, 1, 1, 1) is None
def test_average_of_the_exchanges():
    from bot import view
    line = lambda v: [[100, v], [110, v+10]]; m = dict(close=1000, coinbase=line(100), sources=dict(a=line(101), b=line(102), c=line(103), d=line(154))); mean, mid, _ = view.average(m, 110); assert mean[0] == [100, 112.0] and mean[-1] == [110, 122.0] and mid[-1][1] == 112
    assert [105, 117.0] in view.average(m, 105)[0] and view.average(m, 130)[0][-1][0] <= 110+25+2 and view.average(m, 300)[0][-1][0] < 140      # an old price stops counting
    m["sources"].pop("a"); assert view.average(m, 110) == ([], [], [])
def test_waits_when_told_to():
    from bot import feeds; import requests
    r = requests.Response(); r.status_code = 429; r.headers["Retry-After"] = "487"; assert feeds.told_to_wait(requests.HTTPError(response=r)) == 487 and feeds.told_to_wait(ValueError()) == 0; r.status_code = 500; assert feeds.told_to_wait(requests.HTTPError(response=r)) == 0
def test_buying_and_selling_side(monkeypatch):
    from bot import feeds
    monkeypatch.setattr(feeds, "_get", lambda u, **p: [dict(trade_id=9, side="sell", size="2", time="2026-12-28T03:44:14Z"), dict(trade_id=8, side="buy", size="1", time="2026-12-28T03:44:13Z")] if not p.get("before") else []); x, n = feeds.trades(); assert [a[1:] for a in x] == [[-1, 1.0], [1, 2.0]] and n == 9 and feeds.trades(9) == ([], 9)

def dip_world(monkeypatch, tmp_path):      # a made-up market the dip bot can look at: change w to move it
    from bot import dip, feeds, view; import time
    w = dict(gap=70, up=.78, left=10, age=0); mk = dict(ticker="KXBTC15M-26DEC272300-00", close_ts=0, target=50000, move=20); c = copy.deepcopy(C); c["main_rule"].update(min_gap_dollars=0, min_gap_moves=1); c["dip_bot"] = dict(enabled=True, min_drop_cents=5, still_ahead_moves=.5)
    monkeypatch.setattr(feeds, "robinhood", lambda: (50000+w["gap"]+c["price"]["robinhood_offset"], time.time()-w["age"])); monkeypatch.setattr(feeds, "book", lambda t: BOOK(w["up"])); monkeypatch.setattr(dip, "CSV", tmp_path/"dip.csv"); monkeypatch.setattr(dip, "PAGE", tmp_path/"Dip.md"); monkeypatch.setitem(view._live, "market", None)
    def look(pick=None, **k): w.update(k); mk["close_ts"] = time.time()+60*w["left"]; return dip.look(c, mk, pick)
    return dip, c, mk, look
def test_dip_waits_then_buys(monkeypatch, tmp_path):
    """It picks like the main bot, and buys only that side, only once it's cheap enough and BTC is still on its side."""
    dip, c, mk, look = dip_world(monkeypatch, tmp_path); assert look(gap=60) is None and look(gap=70, up=.84) is None and look(up=.78, left=7.9) is None and look(left=10, age=9) is None and look(age=0, left=4, gap=400, up=.97) is None      # too small a gap, too dear, too late, old price, and never a late-rule pick
    said, r = look(gap=70, up=.78, left=10); assert said == "pick" and r["side"] == "up" and r["first_cost"] == .78 and r["entered"] == "" and set(r) == set(dip.COLS)
    assert look(r) == ("wait", .78) and look(r, up=.74) == ("wait", .74) and look(r, up=.73, gap=25)[0] == "wait" and look(r, gap=-60, up=.4)[0] == "wait" and look(r, gap=60, up=.73, left=.9)[0] == "wait" and look(r, left=6, age=9) is None      # not cheap enough, not far enough ahead, on the wrong side, too late
    said, b = look(r, up=.73, gap=40, left=6, age=0); assert said == "buy" and b["cost"] == .73 and b["ahead"] == pytest.approx(.82, abs=.01) and b["multiplier"] == pytest.approx(1.37)
    said, d = look(gap=-70, up=.23, left=9); assert said == "pick" and d["side"] == "down" and look(d, gap=-40, up=.29, left=7)[1]["cost"] == .72 and look(d, gap=40)[0] == "wait"
def test_dip_books(monkeypatch, tmp_path):
    from bot import feeds, view
    dip, c, mk, look = dip_world(monkeypatch, tmp_path); r = look()[1]; r.update(look(r, up=.7, gap=60, left=6)[1]); skipped = dict(look(up=.78, gap=70, left=10)[1], ticker="KXBTC15M-26DEC272315-15"); monkeypatch.setattr(feeds, "result", lambda t: ("yes", 1)); dip.settle([r, skipped]); rows = ledger.read(dip.CSV)
    assert [x["result"] for x in rows] == ["won", "won"] and float(rows[0]["pnl"]) == pytest.approx(14.29*(.3-fee(.7)), abs=.01) and float(rows[1]["pnl"]) == 0 and float(rows[1]["now_pnl"]) == pytest.approx(12.82*(.22-fee(.78)), abs=.01)
    t = dip.PAGE.read_text(); assert "| Waited for the dip | 1 | 100% | 1.43x |" in t and "| Bought every pick at once instead | 2 |" in t and "never got cheap enough: 1, and 100% of them won" in t
    monkeypatch.setattr(ledger, "read", lambda p=None: rows if p and p.name == "dip_trades.csv" else []); b, versus, _ = view.bets(); assert len(b) == 1 and b[0]["first"] == .78 and b[0]["price"] == .7 and versus["dip"].startswith("Buying all its picks at once: +$")      # a pick it never bought isn't a bet
def test_dip_page_agrees_with_the_bot(monkeypatch, tmp_path):
    """The page's three checks are all ticked exactly when the bot would buy."""
    from bot import view; import random; random.seed(3); dip, c, mk, look = dip_world(monkeypatch, tmp_path); r = look()[1]; bought = 0
    for _ in range(3000):
        gap, up, left = random.uniform(-40, 90), round(random.uniform(.55, .85), 2), random.uniform(.2, 10); said = look(r, gap=gap, up=up, left=left); s = view.dip_signal(c, dict(target=50000, close=1e9+60*left, move=20), 50000+gap+c["price"]["robinhood_offset"], 1, BOOK(up), 1e9, r)
        assert (s["state"] == "buy") == (said[0] == "buy") == (s["time_ok"] and s["drop_ok"] and s["ahead_ok"]); bought += said[0] == "buy"
    s = view.dip_signal(c, dict(target=50000, close=1e9+600, move=20), 50070, 1, BOOK(.78), 1e9, None); assert bought > 200 and s["phase"] == "look" and s["state"] == "wait" and s["gap_ok"] and s["price_ok"]

def solo_world(monkeypatch, tmp_path):      # a made-up hour of BTC the solo bot can look at
    from bot import solo, feeds; import time
    w = dict(gap=80, up=.78, left=10, age=0, one=-5, quarter=30, hour=40); now = 1_800_000_003.; c = copy.deepcopy(C); monkeypatch.setattr(time, "time", lambda: now); monkeypatch.setattr(solo, "CSV", tmp_path/"solo.csv"); monkeypatch.setattr(solo, "PAGE", tmp_path/"Solo.md")
    def past():
        p = 50000+w["gap"]; at = now-3; out = [[at-60*n, p+(10 if n % 2 else -10), 1] for n in range(75, -1, -1)]+[[at+60, p, 0]]
        for r in out: r[1] = {at-60: p-w["one"], at-900: p-w["quarter"], at-3600: p-w["hour"]}.get(r[0], r[1])
        return out
    monkeypatch.setattr(feeds, "coinbase", lambda: (50000+w["gap"], now-w["age"])); monkeypatch.setattr(feeds, "minutes", past); monkeypatch.setattr(feeds, "book", lambda t: BOOK(w["up"])); o = {**solo.DEFAULTS, "enabled": True}
    def look(**k): w.update(k); return solo.look(dict(ticker="KXBTC15M-26DEC272300-00", close_ts=now+60*w["left"], target=50000), o)
    return solo, o, w, look, past, now
def test_solo_needs_every_check(monkeypatch, tmp_path):
    solo, o, w, look, past, now = solo_world(monkeypatch, tmp_path); r = look(); assert r["side"] == "up" and r["cost"] == .78 and set(r) == set(solo.COLS) and r["trend1"] < 0 < r["trend15"]
    good = dict(w)
    for bad in (dict(gap=30), dict(up=.834), dict(left=11.2), dict(left=6.9), dict(age=9)): assert look(**{**good, **bad}) is None, bad
    d = look(**{**good, "gap": -80, "up": .23, "one": 5, "quarter": -30, "hour": -40}); assert d["side"] == "down" and d["cost"] == pytest.approx(.78, abs=.011)
def test_solo_page_agrees_with_the_bot(monkeypatch, tmp_path):
    from bot import view; import random; random.seed(4); solo, o, w, look, past, now = solo_world(monkeypatch, tmp_path); bought = 0
    for _ in range(1500):
        g = random.choice((-1, 1)); up = random.uniform(.45, .995); r = look(gap=g*random.uniform(20, 160), up=round(up if g > 0 else 1.01-up, 3), left=random.uniform(7.8, 11.2), one=g*random.uniform(-15, 8), quarter=g*random.uniform(-15, 60), hour=g*random.uniform(-50, 200))
        s = view.solo_signal(o, dict(target=50000, close=now+60*w["left"], minutes=past()), 50000+w["gap"], 0, BOOK(w["up"]), now); assert (s["state"] == "buy") == bool(r), (w, s); assert not r or (s["gap_ok"] and s["price_ok"] and s["side"] == r["side"]); bought += bool(r)
    assert bought > 100
def test_solo_pass_marks(monkeypatch, tmp_path):
    """Nothing is ticked early, a good long run passes, and a long run that luck could explain doesn't."""
    solo, o, *_ = solo_world(monkeypatch, tmp_path); row = lambda i, won: dict(entered="2026-12-28T05:00:00-07:00", side="up", minutes_left=9, gap=50, contracts=11.76, cost=.85, fee=.1, result="won" if won else "lost", pnl=1.66 if won else -10.1)
    assert not any(m[0] for m in solo.marks([], o)) and not any(m[0] for m in solo.marks([row(i, True) for i in range(299)], o)) and all(m[0] for m in solo.marks([row(i, i % 14 != 5) for i in range(400)], o))
    assert [m[0] for m in solo.marks([row(i, i % 7 != 5) for i in range(400)], o)][:2] == [True, False]
    solo.page([row(i, i % 14 != 5) for i in range(400)]); assert "**All met.**" in solo.PAGE.read_text(); solo.page([]); assert "Not ready." in solo.PAGE.read_text()
def filter_world(monkeypatch, tmp_path):      # the solo bot's made-up hour, plus a filter whose answer the test sets
    from bot import solofilter; solo, so, w, slook, past, now = solo_world(monkeypatch, tmp_path); [monkeypatch.setattr(solofilter, k, tmp_path/k) for k in ("CSV", "LOOKS", "PAGE")]; monkeypatch.setattr(solofilter, "_now", {}); e = dict(move=10, basis=0, split=0)
    def look(v=0., ready=True, **k): w.update(k); return solofilter.look(dict(ticker="KXBTC15M-26DEC272300-00", close_ts=now+60*w["left"], target=50000), __import__("math").ceil(w["left"]), {**solofilter.DEFAULTS, "enabled": True}, (e, v) if ready else None)
    return solofilter, w, slook, look, past, now, e
def test_filter_only_judges_what_solo_would_buy(monkeypatch, tmp_path):
    """It offers exactly the solo bot's bets, says yes only when the chance beats the price and fee, and the page agrees."""
    from bot import view; import random; random.seed(6); f, w, slook, look, past, now, e = filter_world(monkeypatch, tmp_path); said = []; o = {**f.DEFAULTS, "enabled": True}
    for _ in range(900):
        g = random.choice((-1, 1)); up = random.uniform(.5, .9); s = slook(gap=g*random.uniform(20, 160), up=round(up if g > 0 else 1.01-up, 3), left=random.uniform(7.8, 11.2), one=g*random.uniform(-15, 8), quarter=0, hour=0); v = random.uniform(-3, 3); r = look(v)
        assert bool(s) == bool(r) and (not s or all(s[k] == r[k] for k in ("side", "cost", "contracts", "gap", "need", "fee")))
        q = view.filter_signal(o, dict(target=50000, close=now+60*w["left"], minutes=past()), 50000+w["gap"], 0, BOOK(w["up"]), now, dict(said=None, e=e, push=v)); assert (q["state"] == "buy") == bool(r and r["said"] == "yes"), (w, q, r)
        if r: assert set(f.COLS)|set(f.LOOK) == set(r) and (r["said"] == "yes") == (r["chance"]-r["cost"]-fee(r["cost"]) > 0 or abs(r["edge"]) < 1e-4); said.append(r["said"])
    assert min(said.count("yes"), said.count("no")) > 40; r = look(0., ready=False, gap=80, up=.78, left=10, one=-5, quarter=30, hour=40); assert r["said"] == "no data" and r["chance"] == ""
    for seen in (dict(said="no"), dict(said=None), None): assert view.filter_signal(o, dict(target=50000, close=now+600, minutes=past()), 50080, 0, BOOK(.78), now, seen)["state"] != "buy"
def test_filter_books(monkeypatch, tmp_path):
    """A yes is a bet, a no is only written down, missing prices mean no bet, and both kinds get their result."""
    from bot import feeds; f, w, slook, look, past, now, e = filter_world(monkeypatch, tmp_path); o = {**f.DEFAULTS, "enabled": True}; rows, looks = [], []; mk = lambda t: dict(ticker=t, close_ts=now+600, target=50000); T = "KXBTC15M-26DEC27{}-00".format
    for t, v in (("2300", 3.), ("2315", -3.)): monkeypatch.setattr(f, "prepare", lambda *a, v=v: (e, v)); assert f.turn(mk(T(t)), 10, 9.95, o, rows, looks) and f._now["ticker"] == T(t)
    assert [r["said"] for r in looks] == ["yes", "no"] and [r["ticker"] for r in rows] == [T("2300")] and f.known(T("2315"))["said"] == "no" and f.known("other") is None
    def late(*a): raise RuntimeError("no fresh btc prices yet")
    monkeypatch.setattr(f, "prepare", late); assert not f.turn(mk(T("2330")), 10, 9.95, o, rows, looks) and len(looks) == 2; assert f.turn(mk(T("2330")), 10, 9.8, o, rows, looks) and looks[-1]["said"] == "no data" and len(rows) == 1
    monkeypatch.setattr(feeds, "result", lambda t: ("yes", "50090")); rows, looks = ledger.read(f.CSV), ledger.read(f.LOOKS); f.settle(rows, looks); assert rows[0]["result"] == "won" and all(r["result"] == "won" for r in looks) and [c[1] for c in f.compare(looks)] == [1, 1] and set(rows[0]) == set(f.COLS)
    s = f.PAGE.read_text(); assert "Said no" in s and "couldn't decide 1 times" in s and not any(m[0] for m in f.marks(rows, looks, o))
def test_filter_prices_must_be_fresh(monkeypatch):
    """A slow price that fails once is used again while it's young enough. A missing Bitcoin minute is never papered over."""
    import pandas as pd; from bot import filter_signals as fs; at = 1_800_000_000; line = lambda a, b, step: pd.DataFrame(dict(x=1.), index=range(b-(b-a)//step*step, b+1, step)); monkeypatch.setattr(fs, "_have", {}); down = set(); late = {}
    def ask(k, step):
        def f(a, b):
            if k in down: raise OSError(k)
            return line(a, b-late.get(k, 0), step)
        return f
    monkeypatch.setattr(fs, "ASK", {k: ask(k, 3600 if k in ("funding", "dvol") else 60) for k in ("btc", "eth", "sol", "perp", "funding", "dvol")})
    h = fs.refresh(at); assert len(h["btc"]) == 14*1440 and h["btc"].index[-1] == at; down.update(("dvol", "perp")); assert fs.refresh(at+240)["dvol"].index[-1] == at
    for bad, when in ((lambda: None, at+900), (lambda: (down.clear(), down.add("btc")), at+960), (lambda: (down.clear(), late.update(eth=60)), at+1020)):
        bad()
        with pytest.raises((RuntimeError, OSError)): fs.refresh(when)
def test_filter_model_and_signals():
    """The saved model gives the study's answers, and the signals don't change when older or later prices are added."""
    import numpy as np, pandas as pd; from bot import solofilter as f, filter_signals as fs; m = f.model(); assert m["cut"].shape[0] == 150 and len(m["blend"]) == 14 and len(m["names"]) == 95
    n = 4*1440; at = 1_800_000_000; g = np.random.default_rng(2); ts = at-60*np.arange(n-1, -1, -1); make = lambda p0: (lambda c: pd.DataFrame(dict(open=np.r_[c[0], c[:-1]], high=np.maximum(c, np.r_[c[0], c[:-1]])+p0*1e-5, low=np.minimum(c, np.r_[c[0], c[:-1]])-p0*1e-5, close=c, vol=(v := g.uniform(5, 50, n)), buy=v*g.uniform(.2, .8, n)), index=ts))(p0*np.exp(np.cumsum(g.normal(0, 4e-4, n))))
    h = dict(btc=make(5e4), eth=make(3e3), sol=make(150.)); h["perp"] = h["btc"][["close"]]+3; h["funding"] = pd.DataFrame(dict(funding=g.normal(0, 1e-5, 96)), index=at-3600*np.arange(95, -1, -1)); h["dvol"] = pd.DataFrame(dict(dvol=np.full(96, 45.)), index=h["funding"].index)
    F = fs.build(h, m["charts"], m["after"]); cut = {k: x[x.index <= at-600] for k, x in h.items()}; a, b = fs.build(cut).iloc[-1], F.loc[at-600]; names = [k for k in m["names"] if k != "twin"]; assert np.allclose(a[names].astype(float), b[names].astype(float), atol=1e-3, equal_nan=True)
    x = f.push(F.iloc[-1], float(F.p.iloc[-1])-50, 10); assert -3 < x < 3 and np.isfinite(F.twin.iloc[-1]); e = dict(move=20, basis=0, split=0); assert f.chance(60, 10, .7, e, .5) > f.chance(60, 10, .7, e, 0.) > f.chance(60, 10, .7, e, -.5)
def predict_world(monkeypatch, tmp_path):      # a made-up BTC, Bitstamp and Kalshi the prediction bot can look at
    from bot import predict, feeds; import time
    now = 1_800_000_003.; at = 1_800_000_000; w = dict(gap=80, up=.7, k=10, basis=5, apart=0, age=0); monkeypatch.setattr(time, "time", lambda: now); [monkeypatch.setattr(predict, k, tmp_path/k) for k in ("CSV", "LOOKS", "WAITING", "PAGE")]; monkeypatch.setattr(predict, "_extras", {})
    price = lambda t: 50000+(10 if t//60 % 2 else -10); mk = lambda: dict(ticker="KXBTC15M-26DEC272300-00", close_ts=at+60*w["k"], target=50000)
    def get(url, **p):
        if "bitstamp" in url: return dict(data=dict(ohlc=[dict(timestamp=str(at-60*n-60), close=str(price(at-60*n)-(w["apart"] if n == 0 else 0))) for n in range(69, -1, -1)]))
        o = mk()["close_ts"]-900; return dict(markets=[dict(close_time=dt.datetime.fromtimestamp(o-900*n+900, dt.timezone.utc).isoformat(), floor_strike=50000+w["basis"]) for n in range(1, 8)])
    monkeypatch.setattr(feeds, "_get", get); monkeypatch.setattr(feeds, "minutes", lambda: [[at-60*n, price(at-60*n), 1] for n in range(200, -2, -1)]); monkeypatch.setattr(feeds, "coinbase", lambda: (50000+w["gap"], now-w["age"])); monkeypatch.setattr(feeds, "book", lambda t: BOOK(w["up"])); o = {**predict.DEFAULTS, "enabled": True}
    def look(**k): w.update(k); return predict.look(mk(), w["k"], o)
    return predict, o, w, look, mk, now
def test_predict_measures_the_same_as_the_research():
    from bot import predict; at = 1_800_000_000; c = {at-60*n: 50000+(10 if n % 2 else -10) for n in range(200)}; e = predict.extras(c, {t: p-3 for t, p in c.items()}, [(at-900*n, 50000+n) for n in range(9, 0, -1)], at)
    assert e["basis"] == 4.5 and e["split"] == 0 and e["move"] == pytest.approx(20, abs=.5)      # the median of the latest 8 targets, 1 to 8 dollars above Coinbase
    assert predict.extras({t: p for t, p in c.items() if t < at-300}, c, [], at) is None and predict.extras(c, {}, [], at) is None
def test_predict_chance():
    """Close to Kalshi's price, higher when BTC is further up or Kalshi runs above Coinbase, and it buys only with 2 cents to spare."""
    from bot import predict; e = dict(move=20, basis=0, split=0); f = lambda gap, mid=.6, **k: predict.chance(gap, 8, mid, {**e, **k}); assert abs(f(20)-.6) < .03 and f(60) > f(20) > f(-20) and f(20, basis=15) > f(20) and all(0 < f(g, m) < 1 for g in (-900, 900) for m in (.001, .999))
    s, n, c, p, edge = predict.choose(.7, (10, .66), (10, .35)); assert s == "up" and edge == pytest.approx(.7-.66-fee(.66)); assert predict.choose(.6, (10, .66), (10, .35))[0] == "down" and predict.choose(.6, (0, None), (0, None)) is None
def test_predict_page_agrees_with_the_bot(monkeypatch, tmp_path):
    from bot import view; import random; random.seed(5); predict, o, w, look, mk, now = predict_world(monkeypatch, tmp_path); sides = set(); bought = 0
    for _ in range(1200):
        up = round(random.uniform(.1, .9), 3); seen, r = look(gap=random.uniform(-150, 150), up=up, k=random.randint(1, 14), basis=random.uniform(-15, 25), apart=random.uniform(-30, 30), age=random.choice((0, 0, 0, 9)))
        m = dict(ticker=mk()["ticker"], target=50000, close=mk()["close_ts"]); s = view.predict_signal(o, m, 50000+w["gap"], w["age"], BOOK(up), now, predict.known(m["ticker"])); assert (s["state"] == "buy") == bool(r), (w, s)
        if r: assert s["side"] == r["side"] and set(r) == set(predict.COLS) and r["edge"] >= .0199 and set(seen) == set(predict.LOOK); sides.add(r["side"]); bought += 1
    assert bought > 60 and sides == {"up", "down"} and view.predict_signal(o, m, 50100, 0, BOOK(.5), now, None)["state"] != "buy"
def test_predict_books(monkeypatch, tmp_path):
    """A finished market moves its looks to the log once, settles the bet and writes the page."""
    predict, o, w, look, mk, now = predict_world(monkeypatch, tmp_path); from bot import feeds; seen, _ = look(); row = dict(ticker=seen["ticker"], entered=seen["at"], side="up", btc=50080, target=50000, gap=80, minutes_left=9.9, chance=.75, cost=.7, edge=.03, contracts=14.28, fee=.21, result="", settled_at="", pnl="", eager="Normal", need=2)
    monkeypatch.setattr(feeds, "result", lambda t: (None, None)); assert predict.settle([row], [seen]) == [seen] and not predict.LOOKS.exists()
    monkeypatch.setattr(feeds, "result", lambda t: ("yes", "50090")); assert predict.settle([row], [seen]) == [] and row["result"] == "won" and row["pnl"] == pytest.approx(4.07, abs=.02) and len(ledger.read(predict.LOOKS)) == 1 and predict.waiting() == [] and "1 looks at 1 markets" in predict.PAGE.read_text() and predict.settle([row], []) == []


# ---- real bets, against a stand-in for Kalshi
class Fake:
    """Plays Kalshi: checks the signature, then answers each call from `on`."""
    def __init__(s): s.sent, s.on, s.asked = [], {}, []
    def reply(s, method, url, headers, body=None):
        import base64, json as js, requests
        from cryptography.hazmat.primitives import serialization
        from bot import real_money as rm
        path = url.removeprefix(rm.SITE); k = serialization.load_pem_public_key(rm.public().encode()); rsa = () if len(rm.public()) < 200 else (rm.padding.PSS(rm.padding.MGF1(rm.hashes.SHA256()), rm.padding.PSS.DIGEST_LENGTH), rm.hashes.SHA256()); k.verify(base64.b64decode(headers["KALSHI-ACCESS-SIGNATURE"]), (headers["KALSHI-ACCESS-TIMESTAMP"]+method+path).encode(), *rsa)
        s.asked.append(path); a = s.on[path.removeprefix(rm.API)]; a = a(body) if callable(a) else a
        if isinstance(a, Exception): raise a
        r = requests.Response(); r.status_code, r._content = a[0], js.dumps(a[1]).encode(); return r
    def get(s, url, params=None, headers=None, **k): return s.reply("GET", url, headers)
    def post(s, url, json=None, headers=None, **k): s.sent.append(json); return s.reply("POST", url, headers, json)
ORDERS = "/portfolio/events/orders"
@pytest.fixture
def real(monkeypatch):
    from bot import feeds, real_money as rm
    k = Fake(); monkeypatch.setattr(rm, "_s", k); monkeypatch.setattr(rm.sys, "platform", "darwin"); monkeypatch.setattr(rm, "stopped", lambda: False); c = load_config(); c["main_rule"]["min_multiplier"] = 1.2
    c["real_money"] = dict(dollars_per_bet=10, max_loss_per_day=25, max_worse_cents=1, most_eager="Normal"); k.cfg = c; monkeypatch.setattr(rm, "load_config", lambda: c); k.rm = rm
    monkeypatch.setattr(feeds, "_get", lambda url, **p: dict(series=dict(exchange_index=2))); monkeypatch.setattr(feeds, "result", lambda t: (None, None))
    k.on = {"/portfolio/balance": (200, dict(balance_dollars="80.00", portfolio_value_dollars="20.00", balance_breakdown=[dict(exchange_index=0, balance="30.00"), dict(exchange_index=2, balance="50.00")])), "/portfolio/positions": (200, dict(market_positions=[])),
            ORDERS: lambda o: (201, dict(order_id="O1", fill_count=o["count"], remaining_count="0.00"))}
    rm.make_key(); rm.connect("1A2b3c4d-0000-4000-8000-000000000000"); assert not rm.is_on(); rm.switch(True); return k
def main_bet(ticker="KXBTC15M-26DEC282145-45", side="up", cost=.8, rule="main", eager="Normal", ago=0): return dict(ticker=ticker, entered=(dt.datetime.now().astimezone()-dt.timedelta(seconds=ago)).isoformat(timespec="seconds"), rule=rule, side=side, cost=cost, eager=eager)
def test_real_order_words(real):
    rm = real.rm; o = rm.settings(real.cfg); from decimal import Decimal as D
    up, down = rm.order("i", "T", "up", D(".81"), 10), rm.order("i", "T", "down", D(".81"), 10)
    assert (up["side"], up["price"], up["count"], up["time_in_force"]) == ("bid", "0.8100", "12.34", "immediate_or_cancel") and (down["side"], down["price"], down["count"]) == ("ask", "0.1900", "12.34")
    p = lambda cost, rule="main": float(rm.best_offer(cost, rule, real.cfg, o)); assert p(.8) == .81 and p(.83) == .83 and p(.8321) == .83 and p(.6543) == .66 and p(.987, "late") == .99 and p(.95, "late") == .96 and p(.9512, "late") == .961 and p(.095) == .1
def test_real_bet_from_start_to_end(real, monkeypatch):
    from bot import feeds
    rm = real.rm; r = rm.copy("solo", main_bet(side="down")); assert r["status"] == "filled" and len(real.sent) == 1 and rm.copy("solo", main_bet(side="down")) is None and len(real.sent) == 1
    real.on["/portfolio/fills"] = (200, dict(fills=[dict(order_id="O1", count_fp="10.00", yes_price_dollars="0.2000", no_price_dollars="0.8000", fee_cost="0.112"), dict(order_id="O1", count_fp="2.34", yes_price_dollars="0.1900", no_price_dollars="0.8100", fee_cost="0.026"), dict(order_id="mine", count_fp="99", yes_price_dollars=".5", no_price_dollars=".5", fee_cost="1")]))
    rm.look(); b, = rm.bets(); assert b["confirmed"] and float(b["cost"]) == pytest.approx(.8019, abs=1e-4) and float(b["fee"]) == pytest.approx(.138)
    monkeypatch.setattr(feeds, "result", lambda t: ("yes", 1)); rm.look(); s = rm.state(); assert s["today"] == s["profit"] == -10.03 and s["finished"] == 1 and s["money"] == (80, 50, 100)
def test_real_lost_answers_are_never_sent_again(real):
    import requests
    rm = real.rm; real.on[ORDERS] = requests.ReadTimeout(); assert rm.copy("solo", main_bet())["status"] == "sending" and rm.copy("solo", main_bet()) is None and len(real.sent) == 1
    def age(s): rm._change(real.sent[0]["client_order_id"], entered=main_bet(ago=s)["entered"])
    assert rm.at_stake(rm.bets()[0]) == pytest.approx(10.13, abs=.02); real.on["/portfolio/orders"] = (200, dict(orders=[])); age(60); rm.look(); assert rm.bets()[0]["status"] == "sending"      # not there yet, so it still counts as at risk
    rm.look(); real.on["/portfolio/orders"] = (200, dict(orders=[dict(client_order_id="other", order_id="X", fill_count_fp="5"), dict(client_order_id=real.sent[0]["client_order_id"], order_id="O9", fill_count_fp="12.34")])); real.on["/portfolio/fills"] = (200, dict(fills=[]))
    rm.look(); b, = rm.bets(); assert (b["status"], b["order_id"]) == ("filled", "O9") and len(real.sent) == 1
def test_real_lost_before_kalshi(real):
    rm = real.rm; real.on[ORDERS] = (503, dict(error=dict(code="service_unavailable"))); rm.copy("solo", main_bet()); rm._change(real.sent[0]["client_order_id"], entered=main_bet(ago=200)["entered"]); real.on["/portfolio/orders"] = (500, {}); rm.look(); assert rm.bets()[0]["status"] == "sending"
    real.on["/portfolio/orders"] = (200, dict(orders=[])); rm.look(); assert rm.bets()[0]["status"] == "lost" and rm.lost(rm.bets()) == 0 and len(real.sent) == 1
def test_real_refusals(real):
    rm = real.rm; real.on[ORDERS] = (404, dict(error=dict(code="insufficient_shard_balance", message="x"))); r = rm.copy("solo", main_bet()); assert r["status"] == "refused" and rm.MOVE_MONEY in r["why"] and rm.lost(rm.bets()) == 0
    real.on[ORDERS] = (201, dict(order_id="O2", fill_count="0.00", remaining_count="0.00")); assert rm.copy("solo", main_bet("B"))["status"] == "nothing" and rm.lost(rm.bets()) == 0
def test_real_reasons_not_to_bet(real, monkeypatch):
    rm = real.rm; why = lambda n, **k: rm.copy("solo", main_bet(f"T{n}", **k))["why"]
    assert "slider" in why(1, eager="Very eager") and "too long" in why(2, ago=30); real.on["/portfolio/positions"] = (200, dict(market_positions=[dict(ticker="T3", position_fp="-4.00")])); assert "other side" in why(3)
    real.on["/portfolio/positions"] = (500, {}); assert "couldn't check" in why(4); real.on["/portfolio/positions"] = (200, dict(market_positions=[])); rm.switch(False); assert "switched off" in why(5)
    rm.switch(True); monkeypatch.setattr(rm, "stopped", lambda: True); assert "STOP" in why(6); assert not real.sent
def test_real_follows_main_at_any_setting(real):
    rm = real.rm; rm.press(dict(do="follow", bot="main")); go = lambda n, e: rm.copy("main", main_bet(f"E{n}", eager=e)); assert "stop at Normal" in go(0, "Eager")["why"] and not real.sent
    real.cfg["real_money"]["most_eager_main"] = "Very eager"; assert go(1, "Very eager")["status"] == "filled" and real.sent[0]["price"] == "0.8100"      # same price limit as at Normal
    rm.press(dict(do="follow", bot="dip")); assert "stop at Normal" in rm.copy("dip", main_bet("E3", eager="Eager"))["why"]
    real.cfg["real_money"]["most_eager_main"] = "Wild"
    with pytest.raises(ValueError): go(4, "Normal")
    c = load_config()["real_money"]; assert (c["most_eager"], c.get("most_eager_main")) == ("Normal", None)
def test_real_daily_stop(real):
    rm = real.rm
    for n in range(2): rm.copy("solo", main_bet(f"L{n}")); rm._change(real.sent[-1]["client_order_id"], result="lost", confirmed="yes", pnl="-10.1")
    assert "past $25" in rm.copy("solo", main_bet("L2"))["why"] and len(real.sent) == 2 and rm.state()["held"]      # a third loss would make $30
    for r in rm.bets(): rm._change(r["id"], entered=(dt.datetime.now().astimezone()-dt.timedelta(days=2)).isoformat())
    assert not rm.state()["held"]; real.cfg["real_money"]["max_loss_total"] = 25; assert "total loss" in rm.copy("solo", main_bet("L3"))["why"]
    del real.cfg["real_money"]["max_loss_per_day"]
    with pytest.raises(ValueError): rm.copy("solo", main_bet("L4"))
    assert len(real.sent) == 2 and "blocked" in rm.state()["trouble"]
def test_real_only_in_the_right_place(real, monkeypatch, tmp_path):
    import os
    rm = real.rm; assert rm.ROOT not in rm.Path.home().joinpath(".kalshi-bots").parents and oct(os.stat(rm.DIR/"kalshi.key").st_mode)[-3:] == "600" and "PRIVATE" not in str(rm.state())
    monkeypatch.setattr(rm, "ROOT", tmp_path); assert not rm.is_on(); monkeypatch.undo()
def test_real_switch_needs_money_and_a_good_key(real):
    rm = real.rm; assert rm.press(dict(do="off"))["on"] is False; real.on["/portfolio/balance"] = (200, dict(balance_dollars="80", portfolio_value_dollars="0", balance_breakdown=[dict(exchange_index=0, balance="80")])); assert "crypto part" in rm.press(dict(do="on"))["error"] and not rm.is_on()
    real.on["/portfolio/balance"] = (401, dict(error=dict(code="authentication_error", details="NOT_FOUND"))); assert "Key ID" in rm.press(dict(do="connect", key_id="99999999-0000-4000-8000-000000000000"))["error"] and rm._load("account.json")["key_id"].startswith("1a2b")
MOVE = "/portfolio/intra_exchange_instance_transfer"
def parts(real, crypto, **other): real.on["/portfolio/balance"] = (200, dict(balance_dollars=str(crypto+sum(other.values())), portfolio_value_dollars="0", balance_breakdown=[dict(exchange_index=2, balance=str(crypto))]+[dict(exchange_index=int(k[1:]), balance=str(v)) for k, v in other.items()]))
def test_real_keeps_the_whole_balance_ready(real):
    rm = real.rm; real.on[MOVE] = (200, dict(transfer_id="T")); parts(real, 11.36, p0=9.8, p1=0); again = lambda: (rm._now.update(at=0), rm.look())
    again(); again(); assert not real.sent and rm.state()["moves"] is False and rm.state()["others"] == 9.8      # off until the owner switches it on
    s = rm.press(dict(do="move_on")); b, = real.sent; assert s["moves"] and "error" not in s and s["moved"][0] == 9.8 and rm.uuid.UUID(b.pop("client_transfer_id"))
    assert b == dict(source="event_contract", destination="event_contract", source_exchange_shard=0, destination_exchange_shard=2, amount=98000)      # $9.80 in hundredths of a cent
    parts(real, 21.16, p0=0); rm.look(); assert rm.state()["money"][1] == 21.16 and rm.state()["others"] == 0 and len(real.sent) == 1      # looks again right away
    parts(real, 21.16, p0=10.009, p3=2); again(); assert len(real.sent) == 1; again(); assert [(x["source_exchange_shard"], x["amount"]) for x in real.sent[1:]] == [(0, 100000), (3, 20000)]      # a deposit moves once it was there for two checks
    parts(real, 33.16, p0=5); again(); parts(real, 33.16, p0=3); again(); assert real.sent[-1]["amount"] == 30000; rm.press(dict(do="move_off")); again(); again(); assert len(real.sent) == 4 and not rm.moves()
def test_real_moving_money_goes_wrong(real, monkeypatch):
    import requests
    rm = real.rm; again = lambda: (rm._now.update(at=0), rm.look()); parts(real, 11, p0=9); real.on[MOVE] = (403, dict(error=dict(code="insufficient_scope"))); s = rm.press(dict(do="move_on")); assert "isn't allowed" in s["move_trouble"] and s["moved"] is None and len(real.sent) == 1
    again(); again(); assert len(real.sent) == 1      # waits ten minutes
    rm._now["move_wait"] = 0; real.on[MOVE] = requests.ReadTimeout(); again(); assert len(real.sent) == 2 and "no clear answer" in rm.state()["move_trouble"]; rm._now["move_wait"] = 0; parts(real, 20, p0=0); again(); again(); assert len(real.sent) == 2 and not rm.state()["move_trouble"]      # it had gone through after all
    parts(real, 20, p0=5); monkeypatch.setattr(rm, "stopped", lambda: True); again(); again(); assert len(real.sent) == 2; monkeypatch.setattr(rm, "stopped", lambda: False)
    monkeypatch.setattr(rm.feeds, "_get", lambda url, **p: dict(series={})); again(); again(); assert len(real.sent) == 2      # doesn't know which part is for crypto, so nothing moves
def pem(k):
    from cryptography.hazmat.primitives import serialization as z
    return k.private_bytes(z.Encoding.PEM, z.PrivateFormat.TraditionalOpenSSL, z.NoEncryption()).decode()
def test_real_accepts_a_key_the_owner_already_has(real, tmp_path):
    """Kalshi's own keys are RSA. A wrong one changes nothing, and the pasted text never comes back to the page."""
    from cryptography.hazmat.primitives.asymmetric import rsa
    rm = real.rm; mine = pem(rsa.generate_private_key(65537, 2048)); id = "99999999-0000-4000-8000-000000000000"; go = lambda **k: rm.press(dict(do="connect", key_id=id, private=mine)|k)
    assert "Disconnect" in go()["error"] and rm.is_on(); assert rm.press(dict(do="disconnect"))["connected"] is False; made = rm.press(dict(do="key"))["public"]
    assert "private key" in go(private="-----BEGIN nonsense")["error"] and rm.public() == made
    good = real.on["/portfolio/balance"]; real.on["/portfolio/balance"] = (401, dict(error=dict(code="authentication_error"))); s = go(); assert "Key ID" in s["error"] and rm.public() == made and not s["connected"]
    real.on["/portfolio/balance"] = good; s = go(); assert s["connected"] and not s["on"] and s["public"] != made and "PRIVATE" not in str(s) and rm._load("account.json")["key_id"] == id      # the stand-in checks the signature too
def test_real_other_copy_is_left_alone(real, tmp_path):
    from cryptography.hazmat.primitives.asymmetric import rsa
    rm = real.rm; a = rm._load("account.json"); rm._save("account.json", __import__("json").dumps(dict(a, folder=str(tmp_path)))); was = rm.public(); s = rm.press(dict(do="connect", key_id=a["key_id"], private=pem(rsa.generate_private_key(65537, 2048)))); assert "Another copy" in s["error"] and rm.public() == was
def test_real_change_of_account(real, monkeypatch):
    rm = real.rm; rm.copy("solo", main_bet()); assert "still open" in rm.press(dict(do="disconnect"))["error"] and rm.connected() and rm.is_on()
    rm._change(real.sent[0]["client_order_id"], result="lost", pnl="-10", confirmed="yes"); s = rm.press(dict(do="disconnect")); assert "error" not in s and not s["connected"] and not s["on"] and s["money"] is None and not s["bets"] and not rm.public() and not s["public"]
    old, = rm.DIR.glob("before-*"); assert len(ledger.read(old/"bets.csv")) == 1 and not list(old.glob("*.key"))
    rm.make_key(); rm.connect("99999999-0000-4000-8000-000000000000"); s = rm.state(); assert s["connected"] and not s["on"] and s["profit"] == 0 and s["below"] == 0
# ---- a Polymarket key, for reading only
@pytest.fixture
def poly(monkeypatch):
    import base64, requests, json as js
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from cryptography.hazmat.primitives import serialization as z
    from bot import polymarket as pm
    key = ed25519.Ed25519PrivateKey.generate(); raw = key.private_bytes(z.Encoding.Raw, z.PrivateFormat.Raw, z.NoEncryption()); pub = key.public_key(); open_ = pub.public_bytes(z.Encoding.Raw, z.PublicFormat.Raw)
    class Site:
        answer = (200, dict(balances=[dict(currency="USD", currentBalance=12.5, buyingPower=10)])); calls = []
        def get(s, url, headers=None, **k):
            path = url.removeprefix("https://api.polymarket.us"); s.calls.append(path)
            if isinstance(s.answer, Exception): raise s.answer
            r = requests.Response(); r.status_code, body = s.answer
            try: pub.verify(base64.b64decode(headers["X-PM-Signature"]), (headers["X-PM-Timestamp"]+"GET"+path).encode()); assert headers["X-PM-Access-Key"] == "abcd-1234-key"
            except Exception: r.status_code, body = 401, {}
            r._content = js.dumps(body).encode(); return r
    site = Site(); site.calls = []; monkeypatch.setattr(pm, "_s", site); site.pm, site.secret = pm, base64.b64encode(raw+open_).decode(); return site
def test_polymarket_key(poly):
    import base64, os, requests
    from bot import real_money as rm
    pm = poly.pm; go = lambda **k: pm.press(dict(do="connect", key_id=" abcd-1234-key ", secret=poly.secret)|k); assert not pm.connected() and pm.look() is None and not poly.calls
    assert "Secret Key" in go(secret="abc")["error"] and "Key ID" in go(key_id="")["error"] and not poly.calls; assert "doesn't accept" in go(secret=base64.b64encode(b"x"*32).decode())["error"] and not pm.connected()
    s = go(secret=poly.secret[:40]+"\n"+poly.secret[40:]); assert s["connected"] and s["money"] == (10, 12.5) and "error" not in s and poly.secret not in str(s) and oct(os.stat(rm.DIR/pm.FILE).st_mode)[-3:] == "600"
    n = len(poly.calls); pm.look(); assert len(poly.calls) == n; poly.answer = requests.ConnectionError(); s = pm.press(dict(do="check")); assert s["connected"] and s["money"] is None and "isn't answering" in s["trouble"]
    poly.answer = (200, dict(balances=[])); assert pm.press(dict(do="check"))["money"] == (0, 0); assert not pm.press(dict(do="forget"))["connected"] and not (rm.DIR/pm.FILE).exists()
    with pytest.raises(ValueError): pm.headers("GET", "/x")
def test_polymarket_key_only_reads(poly):
    """There is no way from this key to a bet, and real Kalshi betting doesn't notice it."""
    import inspect; code = inspect.getsource(poly.pm); assert code.count("_s.") == 1 and "_s.get(" in code and not any(x in code for x in (".post(", ".put(", ".delete(", "/orders"))
    from bot import real_money as rm; before = rm.is_on(), rm.connected(); poly.pm.press(dict(do="connect", key_id="abcd-1234-key", secret=poly.secret)); assert (rm.is_on(), rm.connected()) == before == (False, False) and set(poly.calls) == {"/v1/account/balances"}
def test_long_keys_get_through_the_page(monkeypatch):
    import http.client, json, threading
    from bot import polymarket, view
    got = []; monkeypatch.setattr(view.real_money, "press", lambda j: got.append(j) or {}); monkeypatch.setattr(polymarket, "press", lambda j: got.append(j) or {}); s = view.Server(("127.0.0.1", 0), view.Handler); threading.Thread(target=s.serve_forever, daemon=True).start()
    def ask(path, n, **h): c = http.client.HTTPConnection("localhost", s.server_port, timeout=5); c.request("POST", path, body=json.dumps(dict(private="x"*n)), headers={"X-Bots": "1", **h}); return c.getresponse().status
    assert ask("/real", 3300) == ask("/poly", 100) == 200 and len(got) == 2; assert ask("/poly", 9000) == 400 and ask("/eager", 300) == 400 and ask("/poly", 9, Origin="http://evil.example") == 403 and len(got) == 2; s.shutdown()
def test_real_follows_a_bot_and_never_disturbs_it(real, monkeypatch):
    import threading
    rm = real.rm; got = threading.Event(); monkeypatch.setattr(rm, "copy", lambda b, t: (got.set(), 1/0)); rm.follow("solo", main_bet()); assert got.wait(3); got.clear(); rm.switch(False); rm.follow("solo", main_bet()); assert not got.wait(.3)
def test_real_hidden_from_other_peoples_devices(monkeypatch):
    import http.client, json, threading
    from bot import view
    monkeypatch.setattr(view, "state", lambda: {}); monkeypatch.setattr(view, "sharing", lambda: True)
    for door, shown in ((view.Handler, True), (view.Guest, False)):
        s = view.Server(("127.0.0.1", 0), door); threading.Thread(target=s.serve_forever, daemon=True).start(); c = http.client.HTTPConnection("127.0.0.1", s.server_port); c.request("GET", "/state"); assert ("real" in json.loads(c.getresponse().read())) is shown
        c.request("POST", "/real", '{"do":"off"}', {"X-Bots": "1"}); r = c.getresponse(); r.read(); assert r.status == (200 if shown else 403); c.close()
        c.request("POST", "/real", '{"do":"off"}'); r = c.getresponse(); r.read(); assert r.status == 403; s.shutdown()
def test_real_follows_only_the_chosen_bot(real, monkeypatch):
    import re
    rm = real.rm; got = []; monkeypatch.setattr(rm, "copy", lambda b, t: got.append(b)); monkeypatch.setattr(rm.threading, "Thread", lambda target: type("T", (), dict(start=staticmethod(target)))); assert rm.following() == "solo"
    for b in rm.BOTS: rm.follow(b, main_bet())
    assert got == ["solo"]; assert rm.press(dict(do="follow", bot="main"))["follows"] == "main" and "error" in rm.press(dict(do="follow", bot="limit"))
    for b in rm.BOTS: rm.follow(b, main_bet())
    assert got == ["solo", "main"]; code = "".join((rm.ROOT/"bot"/f"{f}.py").read_text() for f in ("paper", "solo", "chance", "side", "dip", "predict"))
    assert set(re.findall(r'real_money.follow\("(\w+)"', code)) | {"coinbase", "middle"} == set(rm.BOTS) and 'real_money.follow(r["test"], r)' in code
def test_real_never_pays_more_than_the_bots_rule(real):
    rm = real.rm; o = rm.settings(real.cfg); p = lambda bot, rule, cost: float(rm.best_offer(cost, rule, real.cfg, o, bot))
    assert p("solo", "solo", .83) == .83 and p("coinbase", "main", .83) == .83 and p("chance", "chance", .9) == .91 and p("predict", "predict", .4) == .41 and p("dip", "main", .7) == .71
def balance(real, cash, open_=0): real.on["/portfolio/balance"] = (200, dict(balance_dollars=str(cash), portfolio_value_dollars=str(open_), balance_breakdown=[dict(exchange_index=2, balance=str(cash))]))
def test_real_dollars_stay_until_percentages_are_saved(real):
    rm = real.rm; s = rm.state(); assert (s["stake"], s["stop"], s["percent"]) == (10, 25, None); (rm.DIR/"amount.json").write_text('{"dollars": 5}'); s = rm.state(); assert (s["stake"], s["stop"], s["percent"]) == (5, 25, None) and s["on"]
    rm.copy("solo", main_bet()); assert real.sent[0]["count"] == "6.17"; assert "error" in rm.press(dict(do="amount", dollars=9)) and rm.state()["stake"] == 5
def test_real_percentages_from_the_page(real):
    rm = real.rm; set_ = lambda b, s: rm.press(dict(do="percent", bet=b, stop=s)); s = set_(10, 30); assert (s["stake"], s["stop"], s["percent"], s["on"]) == (10, 30, (10, 30), True)      # $80 ready and $20 in open bets
    balance(real, 12.3456); rm.refresh(); s = rm.state(); assert (s["stake"], s["stop"]) == (1.23, 30)      # the bet follows the portfolio, the stop stays for the day
    rm.copy("solo", main_bet()); assert real.sent[0]["count"] == "1.51"      # $1.23 at 81 cents
    for bad in ((30, 30), (28.1, 30), (0, 30), (10, 0), (10, 101), (-1, 30), (1.25, 30), ("5", 30), (None, 30), (True, 30), (float("nan"), 30), (5, float("inf"))): assert "error" in set_(*bad) and rm.percents() == (10, 30)
    real.on["/portfolio/balance"] = (500, {}); assert "Nothing was changed" in set_(5, 20)["error"] and rm.percents() == (10, 30)
    (rm.DIR/"amount.json").write_text("{"); assert "amount" in rm.state()["trouble"]
    with pytest.raises(ValueError): rm.copy("solo", main_bet("B"))
    assert len(real.sent) == 1
def test_real_percent_stop_does_not_move_during_the_day(real):
    rm = real.rm; balance(real, 100); rm.press(dict(do="percent", bet=10, stop=25))
    for n, cash in enumerate((89.9, 80.9)): rm.copy("solo", main_bet(f"L{n}")); balance(real, cash); rm.refresh(); assert rm.state()["stop"] == 25; rm._change(real.sent[-1]["client_order_id"], result="lost", confirmed="yes", pnl=["-10.1", "-9"][n]); assert rm.state()["stop"] == 25
    assert "past $25" in rm.copy("solo", main_bet("L2"))["why"] and len(real.sent) == 2
    assert rm.press(dict(do="percent", bet=10, stop=25))["stop"] == 25 and rm.state()["held"]      # saving again doesn't forget today's losses
    balance(real, 180.9); assert rm.press(dict(do="percent", bet=10, stop=25))["stop"] == 50      # a $100 deposit counts once it is saved again
    (rm.DIR/"day.json").write_text('{"day": "2020-01-01", "worth": 9999}'); assert rm.state()["stop"] == 50
def test_real_deposits_raise_the_daily_stop(real):
    """Only a real deposit raises it, never by more than arrived, and never twice. Winning or an unreadable list changes nothing."""
    import time
    rm = real.rm; LIST = "/portfolio/deposits"; now = int(time.time()); have = lambda x: real.on.update({"/portfolio/balance": (200, dict(balance_dollars=str(x), portfolio_value_dollars="0", balance_breakdown=[dict(exchange_index=2, balance=str(x))]))})
    dep = lambda cents, status="applied", at=now+5, fee=0: dict(id="D", status=status, type="ach", amount_cents=cents, fee_cents=fee, created_ts=now-9999, finalized_ts=at); lst = lambda *x: real.on.update({LIST: (200, dict(deposits=list(x)))}); look = lambda: (rm._now.update(at=0), rm.look(), rm.state())[2]
    have(21); lst(dep(5000, at=now-500)); s = rm.press(dict(do="percent", bet=10, stop=30, total=50)); assert (s["stake"], s["stop"]) == (2.1, 6.3) and not s["deposit_trouble"]      # an older deposit is already in the balance
    assert s["added"] == 0; have(99); s = look(); assert "grew so much" in s["trouble"] and "stop" not in s      # grown without a deposit: no higher stop, and no bet
    lst(dep(7800, "pending", None)); assert "grew so much" in look()["trouble"]
    lst(dep(7800)); s = look(); assert (s["stake"], s["stop"], s["trouble"]) == (9.9, 29.7, ""); assert look()["stop"] == 29.7      # counted once
    have(130); assert look()["stop"] == 29.7; have(60); assert look()["stop"] == 29.7      # neither winning nor losing moves it
    real.on[LIST] = (403, dict(error=dict(code="permission_denied"))); s = look(); assert s["stop"] == 29.7 and "allowed" in s["deposit_trouble"] and s["money"]
    have(180); lst(dep(7800), dep(5000, at=(now+9)*1000, fee=100)); assert look()["stop"] == 44.4      # milliseconds work too, and the fee comes off
    lst(dep(7800, "returned"), dep(5000, fee=100)); assert look()["stop"] == 21      # money the bank took back
    s = rm.press(dict(do="percent", bet=10, stop=30, total=50)); assert s["stop"] == 54      # saving starts from the balance now
def test_real_deposits_pages_and_old_files(real):
    import json, os, time
    rm = real.rm; at = time.time()-600; good = real.on["/portfolio/balance"]; pages = [(200, dict(deposits=[dict(status="applied", amount_cents=1000, fee_cents=0, finalized_ts=int(at)+60)], cursor="next")), (200, dict(deposits=[dict(status="applied", amount_cents=2000, fee_cents=0, finalized_ts=int(at)+90)], cursor=""))]*9
    rm._save("amount.json", json.dumps(dict(bet_percent=10, stop_percent=30, total_percent=50))); rm._save("day.json", json.dumps(dict(day=dt.datetime.now().astimezone().date().isoformat(), worth=70, since=None))); os.utime(rm.DIR/"day.json", (at, at))      # a day that began before deposits were counted
    real.on["/portfolio/deposits"] = lambda b: pages.pop(0); rm.refresh(); assert rm.day_start() == 100 and rm.state()["stop"] == 30; rm.refresh(); assert rm.day_start() == 100
def test_real_stop_can_start_over(real):
    rm = real.rm; go = lambda: rm.press(dict(do="start_over")); assert "percentages" in go()["error"]; balance(real, 40); rm.press(dict(do="percent", bet=10, stop=30, total=100)); rm.copy("solo", main_bet("A", ago=3)); assert "still open" in go()["error"]
    rm._change(real.sent[0]["client_order_id"], result="lost", confirmed="yes", pnl="-12", entered=main_bet(ago=2)["entered"]); balance(real, 28); assert rm.state()["held"]
    s = go(); assert (s["stop"], s["counted"], s["today"], s["finished"], s["held"], s["percent"]) == (8.4, 0, -12, 1, "", (10, 30)) and s["reset"]
    rm.copy("solo", main_bet("B") | dict(entered=(dt.datetime.now().astimezone()+dt.timedelta(seconds=1)).isoformat())); assert len(real.sent) == 2; rm._change(real.sent[1]["client_order_id"], result="lost", confirmed="yes", pnl="-8"); balance(real, 20); rm.refresh()
    s = rm.state(); assert (s["stop"], s["counted"], s["today"]) == (8.4, -8, -20) and "8.4" in s["held"]; s = rm.press(dict(do="percent", bet=10, stop=30)); assert s["stop"] == 8.4 and s["held"]      # new losses count, also after saving again
    real.cfg["real_money"]["max_loss_total"] = 19; assert "total loss" in rm.over_limit(rm.bets(), rm.settings(real.cfg), .1); d = rm._load("day.json"); (rm.DIR/"day.json").write_text(__import__("json").dumps(dict(d, day="2020-01-01"))); assert rm._reset() is None and rm.state()["counted"] == -20
def holding(real, n, ticker="S"): real.on["/portfolio/positions"] = (200, dict(market_positions=[dict(ticker=ticker, position_fp=str(n))]))
def sale_world(real, side="up", held=12.34):
    """The real copy of a Main bet: 12.34 contracts at 80 cents, confirmed."""
    rm = real.rm; rm.press(dict(do="follow", bot="main")); r = rm.copy("main", main_bet("S", side=side)); assert r["status"] == "filled"; rm._change(r["id"], confirmed="yes", cost=".8", fee=".14"); holding(real, held if side == "up" else -held); real.sent.clear(); return rm
def sale_fill(real, n, yes, fee_): real.on["/portfolio/fills"] = (200, dict(fills=[dict(order_id="O1", count_fp=str(n), yes_price_dollars=str(yes), no_price_dollars=str(round(1-yes, 4)), fee_cost=str(fee_))]))
def go_sell(rm, price=.5, ago=0): return rm.sell_copy("main", "S", price, __import__("time").time()-ago)
def test_real_sale_from_start_to_end(real):
    """Sells what the bet bought, once, even when Sam holds more of the same by hand, and the money counts in every total."""
    rm = sale_world(real, held=50); assert rm.lost(rm.bets()) == pytest.approx(10.012); r = go_sell(rm); o, = real.sent
    assert (o["side"], o["price"], o["count"], o["reduce_only"], o["time_in_force"]) == ("ask", "0.4500", "12.34", True, "immediate_or_cancel") and r["sell"] == "filled" and go_sell(rm) is None and len(real.sent) == 1
    assert rm.lost(rm.bets()) == pytest.approx(10.012-12.34*.45+12.34*fee(.45), abs=.01)      # the lowest price it can have got, until Kalshi confirms
    sale_fill(real, 12.34, .49, .22); rm.look(); rm.look(); b, = rm.bets(); assert (b["result"], float(b["pnl"]), b["sold_price"]) == ("sold", -4.19, "0.49"); s = rm.state(); assert (s["today"], s["finished"], s["won"], s["sold"]) == (-4.19, 1, 0, 1) and s["bets"][0]["sold"] == 12.34 and s["counted"] == -4.19
    rm._change(b["id"], worth="100"); assert rm.state()["below"] == pytest.approx(4.19) and rm.copy("main", main_bet("S")) is None      # never buys back in
def test_real_sale_of_down(real):
    rm = sale_world(real, "down"); go_sell(rm, .3); assert (real.sent[0]["side"], real.sent[0]["price"], real.sent[0]["count"]) == ("bid", "0.7500", "12.34"); sale_fill(real, 12.34, .71, .2); rm.look(); rm.look(); b, = rm.bets(); assert b["sold_price"] == "0.29" and float(b["pnl"]) == pytest.approx(12.34*(.29-.8)-.34, abs=.01)
    o = dict(sell_worse_cents=5); assert [float(rm.lowest(p, o)) for p in (.03, .12, .505, .97, .98)] == [.01, .07, .45, .92, .93]
def test_real_sale_of_a_part(real, monkeypatch):
    """The rest is held to the end, and both parts count."""
    from bot import feeds
    for res, won in (("yes", 1), ("no", 0)):
        (real.rm.DIR/"bets.csv").unlink(missing_ok=True); real.on[ORDERS] = lambda o: (201, dict(order_id="O1", fill_count=o["count"], remaining_count="0.00")); monkeypatch.setattr(feeds, "result", lambda t: (None, None)); rm = sale_world(real); real.on[ORDERS] = (201, dict(order_id="O1", fill_count="5.00", remaining_count="0.00")); assert "part" in go_sell(rm)["sell_why"]
        sale_fill(real, 5, .5, .09); rm.look(); rm.look(); b, = rm.bets(); assert b["result"] == "" and rm.at_stake(b) == pytest.approx(10.012-2.41) and go_sell(rm) is None
        monkeypatch.setattr(feeds, "result", lambda t: (res, 1)); rm.look(); b, = rm.bets(); assert b["result"] == ("won" if won else "lost") and float(b["pnl"]) == pytest.approx(7.34*won-10.012+2.41, abs=.01)
def test_real_sale_that_fails_holds_to_the_end(real, monkeypatch):
    from bot import feeds
    rm = sale_world(real); real.on[ORDERS] = (201, dict(order_id="O1", fill_count="0.00", remaining_count="0.00")); r = go_sell(rm); assert r["sell"] == "nothing" and go_sell(rm) is None and len(real.sent) == 1 and rm.at_stake(rm.bets()[0]) == pytest.approx(10.012)
    monkeypatch.setattr(feeds, "result", lambda t: ("yes", 1)); rm.look(); b, = rm.bets(); assert (b["result"], float(b["pnl"])) == ("won", 2.33) and "nobody" in rm.state()["bets"][0]["sell_why"]
def test_real_sale_with_a_lost_answer(real, monkeypatch):
    """Never sent again, and not settled before it's known."""
    import requests
    from bot import feeds
    rm = sale_world(real); real.on[ORDERS] = requests.ReadTimeout(); assert go_sell(rm)["sell"] == "sending" and go_sell(rm) is None and len(real.sent) == 1; id = real.sent[0]["client_order_id"]; monkeypatch.setattr(feeds, "result", lambda t: ("no", 1))
    back = lambda s: rm._change(rm.bets()[0]["id"], sold_at=main_bet(ago=s)["entered"]); real.on["/portfolio/orders"] = (200, dict(orders=[])); back(60); rm.look(); b, = rm.bets(); assert b["sell"] == "sending" and not b["result"] and rm.at_stake(b) == pytest.approx(10.012)
    real.on["/portfolio/orders"] = (200, dict(orders=[dict(client_order_id=id, order_id="O1", fill_count_fp="12.34")])); sale_fill(real, 12.34, .5, .22); rm.look(); rm.look(); rm.look(); assert rm.bets()[0]["result"] == "sold" and len(real.sent) == 1
    rm._change(rm.bets()[0]["id"], result="", pnl="", sell="sending", sold="", sold_sure=""); real.on["/portfolio/orders"] = (200, dict(orders=[])); back(200); rm.look(); assert rm.bets()[0]["sell"] == "lost"; rm.look(); assert rm.bets()[0]["result"] == "lost"
def test_real_reasons_not_to_sell(real, monkeypatch):
    def why(change=lambda rm: None, held=12.34, **k):
        (real.rm.DIR/"bets.csv").unlink(missing_ok=True); real.on["/portfolio/positions"] = (200, dict(market_positions=[])); rm = sale_world(real, held=held); change(rm); r = go_sell(rm, **k); assert not real.sent; return r and r["sell_why"]
    assert "sold some yourself" in why(held=5) and "sold some yourself" in why(held=-20) and "too long" in why(ago=30) and "switched off" in why(lambda rm: rm.switch(False)); real.rm.switch(True)
    assert "couldn't check" in why(lambda rm: real.on.update({"/portfolio/positions": (500, {})})) and "itself" in why(lambda rm: rm._change(rm.bets()[0]["id"], status="sending"))
    assert why(lambda rm: rm._change(rm.bets()[0]["id"], bot="solo")) is None and why(lambda rm: real.cfg["real_money"].update(sell_early=False)) is None; real.cfg["real_money"]["sell_early"] = True
    assert why(lambda rm: rm._change(rm.bets()[0]["id"], result="won", pnl="1")) is None and why(lambda rm: rm._change(rm.bets()[0]["id"], status="nothing")) is None
    (real.rm.DIR/"bets.csv").unlink(); holding(real, 0); rm = sale_world(real); monkeypatch.setattr(rm, "stopped", lambda: True); assert "STOP" in go_sell(rm)["sell_why"] and not real.sent
def test_real_sale_needs_no_balance_and_never_disturbs_main(real, monkeypatch):
    rm = sale_world(real); (rm.DIR/"amount.json").write_text('{"bet_percent": 10, "stop_percent": 30}'); rm._now["money"] = None; assert go_sell(rm)["sell"] == "filled"
    import threading; got = threading.Event(); monkeypatch.setattr(rm, "sell_copy", lambda *a: (got.set(), 1/0)); rm.sell("main", dict(ticker="S"), .5); assert got.wait(3)
def test_real_total_limit(real):
    """Real bets stop before they can fall further below their best point than the limit, on any day, until it is started again. Money moved in or out changes nothing."""
    import json
    rm = real.rm; balance(real, 100); s = rm.press(dict(do="percent", bet=10, stop=90)); assert (s["total_percent"], s["below"], s["total_hit"]) == (50, 0, False); rm.press(dict(do="percent", bet=10, stop=90, total=25)); old = dt.datetime.now().astimezone()-dt.timedelta(days=2)
    def bet(n, pnl, cash):
        r = rm.copy("solo", main_bet(f"L{n}")); assert r["status"] == "filled", r["why"]; rm._change(r["id"], result="won" if pnl > 0 else "lost", confirmed="yes", pnl=str(pnl), entered=(old+dt.timedelta(minutes=n)).isoformat()); balance(real, cash); (rm.DIR/"day.json").unlink(); rm.refresh(); return rm.state()["below"]
    assert bet(0, 25, 1125) == 0 and bet(1, -112.5, 12.5) == 10      # up 25%, a $1,000 deposit, down 10%, then nearly all of it taken out
    assert not rm.state()["held"] and bet(2, -1.25, 11.25) == 19; s = rm.state(); assert s["total_hit"] and "limit, 25% below" in s["held"] and "19.0% below it now" in rm.copy("solo", main_bet("X"))["why"] and len(real.sent) == 3
    balance(real, 5000); (rm.DIR/"day.json").unlink(); rm.refresh(); assert rm.state()["held"]; s = rm.press(dict(do="percent", bet=10, stop=90, total=35)); assert s["total_percent"] == 35 and not s["held"] and s["below"] == 19
    for bad in (0, 9, 101, "9", 1.25, True, float("nan")): assert "error" in rm.press(dict(do="percent", bet=10, stop=90, total=bad)) and rm.total_percent() == 35
    assert rm.press(dict(do="percent", bet=10, stop=90))["total_percent"] == 35; rm.press(dict(do="percent", bet=10, stop=90, total=25)); n = len(rm.bets()); s = rm.press(dict(do="total_again")); assert (s["below"], s["held"], s["finished"]) == (0, "", 3) and len(rm.bets()) == n
    r = rm.copy("solo", main_bet("Y") | dict(entered=(dt.datetime.now().astimezone()+dt.timedelta(seconds=1)).isoformat())); assert rm.state()["below"] == pytest.approx(10.1, abs=.1) and "still open" in rm.press(dict(do="total_again"))["error"]      # an open bet counts as lost
    (rm.DIR/"amount.json").write_text(json.dumps(dict(bet_percent=10, stop_percent=90, total_percent="x"))); assert "total loss limit" in rm.state()["trouble"]
    with pytest.raises(ValueError): rm.copy("solo", main_bet("Z"))
    assert len(real.sent) == 4
def test_real_old_bets_do_not_count_for_the_total_limit(real):
    """Bets written down before the limit existed have no portfolio next to them, and the file still reads and writes."""
    rm = real.rm; balance(real, 9); rm.press(dict(do="percent", bet=10, stop=90)); old = [c for c in rm.COLS if c != "worth"]; row = dict.fromkeys(old, "") | dict(id="a", bot="main", ticker="OLD", entered=main_bet(ago=9000)["entered"], status="filled", bot_cost=".8", contracts="12", cost=".8", asked="12", limit=".8", fee=".1", confirmed="yes", result="lost", pnl="-9.7")
    (rm.DIR/"bets.csv").write_text(",".join(old)+"\n"+",".join(str(row[c]) for c in old)+"\n"); assert rm.state()["below"] == 0; rm.copy("solo", main_bet("N")); a, b = rm.bets(); assert a["pnl"] == "-9.7" and a["worth"] == "" and float(b["worth"]) == 9
def test_real_percentages_need_a_known_balance(real):
    rm = real.rm; rm.press(dict(do="percent", bet=10, stop=30)); rm._now["at"] -= 300; assert "isn't known" in rm.state()["trouble"] and rm.state()["percent"] == (10, 30)
    with pytest.raises(ValueError): rm.copy("solo", main_bet())
    assert rm.press(dict(do="on"))["on"] and rm.state()["stake"] == 10; balance(real, .05); rm.refresh()
    with pytest.raises(ValueError): rm.copy("solo", main_bet())
    assert not real.sent
def test_real_check_button(real):
    rm = real.rm; assert rm.press(dict(do="check"))["money"] == (80, 50, 100); real.on["/portfolio/balance"] = (401, dict(error=dict(code="authentication_error", details="NOT_FOUND"))); s = rm.press(dict(do="check")); assert s["money"] is None and "key" in s["trouble"] and not real.sent

# ---- the positive EV bot
def ev_world(tmp_path, monkeypatch, left=10):
    from bot import ev
    monkeypatch.setattr(ev, "CSV", tmp_path/"ev_trades.csv"); monkeypatch.setattr(ev, "PAGE", tmp_path/"ev.md"); t = 1_800_000_000.; d = ev.Desk(dict(ticker="KXBTC15M-26DEC291745-45", target=50000, close_ts=t+60*left, move=20)); rows = []
    b = lambda bid=.60, ask=.61, buyers=100, sellers=100: dict(up=[(ask, sellers), (round(ask+.01, 2), 50)], down=[(round(1-bid, 4), buyers), (round(1-bid+.01, 4), 70)])
    def step(s, btc=50050, book=None, trades=(), **k):
        for n, x in enumerate(trades): d.trades[(s, n)] = dict(at=t+x[0], taker_side="no" if x[1] == "up" else "yes", yes_price_dollars=str(x[2] if x[1] == "up" else round(1-x[2], 4)), no_price_dollars=str(x[2] if x[1] == "down" else round(1-x[2], 4)), count_fp=str(x[3]))
        d.fetched = t+s; return d.step(t+s, btc, k.get("age", 0), book or b(), rows, ev.settings({}), k.get("stop"))
    return ev, d, rows, step, b
def test_ev_fair_price_and_offers(tmp_path, monkeypatch):
    ev, d, rows, step, b = ev_world(tmp_path, monkeypatch); assert ev.quote(b())[2] == pytest.approx(.605) and ev.quote(b(buyers=300))[2] == pytest.approx(.6075) and ev.quote(dict(up=[], down=[(.4, 1)])) is None
    assert [ev.offer_at(x) for x in (.605, .6049, .61, .3)] == [.60, .59, .60, .29]
    step(0); assert not d.offers      # it hasn't seen enough of Bitcoin yet
    step(6); assert {k: (f["price"], f["queue"]) for k, f in d.offers.items()} == {"up": (.60, 100), "down": (.39, 100)} and d.offers["up"]["want"] == 8.33
def test_ev_waits_its_turn_and_notes_the_price_later(tmp_path, monkeypatch):
    from bot import selling; selling.save("ev", selling.START["cash"], selling.START["early"]); ev, d, rows, step, b = ev_world(tmp_path, monkeypatch); step(0); step(6); step(8, trades=[(6.2, "up", .60, 500), (7, "up", .60, 100), (7, "down", .40, 900)]); assert not rows      # too early for ours, then only the line ahead, then a better price than our Down offer
    assert step(10, trades=[(9, "up", .60, 3)])[0]["contracts"] == 3 and len(rows) == 1 and rows[0]["cost"] == .60; step(12, trades=[(11, "up", .60, 50)]); assert rows[0]["contracts"] == 8.33 and "up" not in d.offers and len(rows) == 1
    for s in range(14, 72, 2): step(s, book=b(.55, .56))
    assert rows[0]["later"] == .555 and "up" not in d.offers      # one bet per side
    step(74, book=b(.30, .31)); step(76, book=b(.20, .21)); assert rows[0]["stop_price"] == .30
    monkeypatch.setattr(ev.feeds, "result", lambda t: ("yes", "50100")); ev.settle(rows); assert rows[0]["pnl"] == pytest.approx(3.33, abs=.01) and rows[0]["stop_pnl"] == pytest.approx(8.33*(.3-.6-fee(.3)), abs=.01) and set(rows[0]) == set(ev.COLS)
    assert "-4.50¢" in ev.PAGE.read_text() and ledger.read(ev.CSV)[0]["result"] == "won"
def test_ev_pulls_its_offers_when_bitcoin_jumps(tmp_path, monkeypatch):
    ev, d, rows, step, b = ev_world(tmp_path, monkeypatch); step(0); step(6); step(8, btc=50075); assert all(f["end"] < 1_800_000_009 for f in d.offers.values())
    step(10, btc=50075, trades=[(8.4, "up", .59, 1)]); assert len(rows) == 1      # it was still up when that trade came, so it counts
    step(14, btc=50075, trades=[(9, "down", .30, 99)]); assert len(rows) == 1 and not d.offers      # by then the Down offer was gone
    for s in range(16, 50, 2): step(s, btc=50075); assert bool(d.offers) == (s >= 46)      # 30 seconds after the last fast moment
    assert "down" in d.offers
def test_ev_stays_out(tmp_path, monkeypatch):
    for left, k in ((2.9, {}), (15, {}), (10, dict(age=11)), (10, dict(stop="off")), (10, dict(book=dict(up=[(.64, 9)], down=[(.40, 9)])))):
        ev, d, rows, step, b = ev_world(tmp_path, monkeypatch, left); step(0, **k); step(6, **k); assert not d.offers
    ev, d, rows, step, b = ev_world(tmp_path, monkeypatch); step(0); step(6); step(200); assert all(f["end"] <= 1_800_000_016 for f in d.offers.values())      # the Mac slept: the offers lapsed
def test_ev_on_the_page(tmp_path, monkeypatch):
    from bot import view; ev, d, rows, step, b = ev_world(tmp_path, monkeypatch); step(0); step(6); m = dict(ticker=d.mk["ticker"], close=d.mk["close_ts"]); monkeypatch.setattr(ev.time, "time", lambda: 1_800_000_007.)
    s = view.ev_signal(ev.settings({}), m, 1_800_000_007., ev.known(m["ticker"])); assert s["state"] == "wait" and s["calm"] and len(s["offers"]) == 2 and not s["problem"] and view.ev_signal({}, m, 1_800_000_007., None)["offers"] == []
    assert "ev" not in view.real_money.BOTS and "real_money" not in (ev.ROOT/"bot"/"ev.py").read_text()
def test_ev_verdict(tmp_path, monkeypatch):
    ev, *_ = ev_world(tmp_path, monkeypatch); r = lambda n, d: [dict(ticker=str(i), cost=.5, later=.5+d+(.01 if i % 2 else -.01)) for i in range(n)]
    assert "Too early" in ev.verdict(r(299, .1)) and "Failed" in ev.verdict(r(300, -.01)) and "Passed" in ev.verdict(r(300, .01)) and "Not clear" in ev.verdict(r(300, .0001)) and "Too early" in ev.verdict([])
def test_stop_ways():
    from bot import stops
    assert stops.worth([(.25, 5), (.30, 5)], 10) == pytest.approx(.725) and stops.worth([(.25, 5)], 10) is None
    assert stops.judge([[9, 60, .01], [8, 55, .02]]) == [] and stops.judge([[9, 60, .06], [8, 50, -.01]]) == ["zero"] and stops.judge([[9, 60, .04], [8, 50, -.01]]) == []
    assert stops.judge([[9, 60, .01], [8, -1, -.3]]) == ["crossed", "soon", "near"] and stops.judge([[9, 100, .01], [8, 40, -.1]]) == ["soon", "near"] and stops.judge([[9, 100, .01], [8, 60, -.1]]) == [] and stops.judge([[9, 5, .01]]) == []
def test_main_holds_while_far_ahead(tmp_path, monkeypatch):
    from bot import stops, view
    monkeypatch.setattr(stops, "CSV", tmp_path/"s.csv"); monkeypatch.setattr(stops, "PAGE", tmp_path/"s.md"); tick = "KXBTC15M-27JAN011930-30"; yes = dict(sell_early=dict(main_bot=True))
    t = dict(dict.fromkeys(ledger.COLS, ""), ticker=tick, entered="2027-01-01T17:25:00-07:00", side="down", target=46807.23, cost=.971, contracts=10.3, fee=.0203); book = lambda bid: dict(down=[(bid+.01, 100)], up=[(1-bid, 100)])
    def play(move, last=132.99):      # the real bet of 1 Jan: $133 ahead with 2 minutes left, and closing in by $156 a minute
        r = stops.new(t)
        for left, lead, bid in ((3.99, 449.39, .99), (2.99, 296.79, .984), (1.97, last, .954)): assert stops.look(r, left, 46807.23-lead, book(bid), move)
        stops.save([r]); monkeypatch.setattr(stops.time, "time", lambda: view.close_of(tick)-60*1.95); return r, stops.sale(yes, t)
    r, x = play(79); assert x is None and r["soon_sold"] == .954 and r["near_sold"] == ""      # 1.2 normal moves ahead: it holds, the old rule sold
    r, x = play(79, 40); assert x["price"] == .954 and r["near_sold"] == .954      # 0.36 normal moves: it sells
    assert play(None)[1]["price"] == .954      # without a normal move it sells like before
def test_old_bets_in_the_stop_test_keep_what_main_did(tmp_path, monkeypatch):
    from bot import stops; f = tmp_path/"s.csv"; monkeypatch.setattr(stops, "CSV", f); monkeypatch.setattr(stops, "PAGE", tmp_path/"s.md"); old = [c for c in stops.COLS if not c.startswith("near")]
    f.write_text(",".join(old)+"\n"+",".join({"ticker": "A", "entered": "2026-12-30T10:00:00-07:00", "side": "up", "cost": ".8", "contracts": "10", "fee": ".1", "soon_left": "3", "soon_sold": ".6", "soon_pnl": "-2.2", "result": "won", "hold_pnl": "1.9"}.get(c, "") for c in old)+"\n")
    s = {w["key"]: w for w in stops.summary()["ways"]}; assert s["near"]["profit"] == s["soon"]["profit"] == -2.2 and s["near"]["sold"] == 1 and s["hold"]["profit"] == 1.9; stops.save(stops.read()); assert stops.read()[0]["near_sold"] == ".6"
def test_stop_test_follows_main_and_sells_nothing(tmp_path, monkeypatch):
    from bot import stops
    monkeypatch.setattr(stops, "CSV", tmp_path/"s.csv"); monkeypatch.setattr(stops, "PAGE", tmp_path/"s.md")
    t = dict(ticker="KXBTC15M-26DEC292315-15", entered="2026-12-29T22:05:00-07:00", side="up", target=100, cost=.75, contracts=10, fee=.1313, result="", pnl=""); r = stops.new(t); book = lambda bid: dict(up=[(bid+.01, 100)], down=[(1-bid, 100)])
    assert stops.look(r, 9, 160, book(.85)) and r["zero_sold"] == "" and stops.look(r, 8, 90, book(.40)); assert r["zero_sold"] == r["crossed_sold"] == r["soon_sold"] == .4 and r["crossed_pnl"] == pytest.approx(10*(.4-.0168-.75)-.1313, abs=.01)
    stops.look(r, 7, 200, book(.9)); assert r["crossed_sold"] == .4 and not stops.look(r, 6, 200, dict(up=[], down=[])); stops.save([r]); assert stops.summary()["open"]["sold"]["crossed"] == .4
    rows = stops.ledger.read(stops.CSV); assert stops.settle(rows, [dict(t, result="won", pnl=2.37)]) and not stops.settle(rows, [dict(t, result="won", pnl=2.37)]); stops.save(rows); s = stops.summary()
    assert s["n"] == 1 and s["open"] is None and s["ways"][0]["profit"] == 2.37 and s["ways"][2]["profit"] < 0 and s["ways"][2]["won"] == 1 and "1 finished bets" in stops.PAGE.read_text()
def test_main_sells_when_about_to_cross(tmp_path, monkeypatch):
    from bot import stops, real_money, guide, view
    monkeypatch.setattr(stops, "CSV", tmp_path/"s.csv"); monkeypatch.setattr(stops, "PAGE", tmp_path/"s.md"); monkeypatch.setattr(ledger, "CSV", tmp_path/"p.csv"); monkeypatch.setattr(ledger, "SKIPS", tmp_path/"k.csv"); monkeypatch.setattr(ledger, "VAULT", tmp_path/"v")
    tick = "KXBTC15M-26DEC292315-15"; t = dict(dict.fromkeys(ledger.COLS, ""), ticker=tick, entered="2026-12-29T22:05:00-07:00", rule="main", side="up", target=100, gap=60, minutes_left=9.5, cost=.75, multiplier=1.33, contracts=10, fee=.1313, eager="Normal"); r = stops.new(t); book = lambda bid: dict(up=[(bid+.01, 100)], down=[(1-bid, 100)])
    yes, no = dict(sell_early=dict(main_bot=True)), dict(stop_test=dict(enabled=True)); at = [view.close_of(tick)-480]; monkeypatch.setattr(stops.time, "time", lambda: at[0])
    stops.look(r, 9, 200, book(.75)); stops.save([r]); assert stops.sale(yes, t) is None
    stops.look(r, 8, 140, book(.5)); stops.save([r]); x = stops.sale(yes, t); assert x["price"] == .5 and stops.sale(no, t) is None and stops.on(yes) and stops.on(no) and not stops.on({})
    at[0] += 40; assert stops.sale(yes, t) is None      # an old look never sells
    ledger.sell(t, x); assert t["result"] == "sold" and t["pnl"] == pytest.approx(10*(.5-.0175-.75)-.1313, abs=.01) and ledger.waiting(t) and stops.sale(yes, t) is None and stops.settle([r], [t]) is False
    monkeypatch.setattr(paper.feeds, "result", lambda k: ("yes", "105")); paper.settle_open([t]); assert t["result"] == "sold" and t["would"] == "won" and t["hold_pnl"] == 2.37 and t["pnl"] < 0 and not ledger.waiting(t) and ledger.right(t)
    assert stops.settle([r], [t]) and r["result"] == "won" and r["hold_pnl"] == 2.37 and "sold 1 bets early" in (tmp_path/"v"/"Scoreboard.md").read_text(); back = ledger.read()[0]; assert back["would"] == "won" and view.bet("main", back, .75, 10, back["pnl"], .13)["sold"] == .5
def test_real_bets_sell_only_when_their_bot_does():
    import inspect; from bot import real_money, stops
    code = {f.name: f.read_text() for f in (real_money.ROOT/"bot").glob("*.py")}; run = inspect.getsource(paper.run)
    assert sorted(n for n, c in code.items() if "real_money.sell" in c.replace("real_money.sells", "")) == ["paper.py", "selling.py"] and code["selling.py"].count("real_money.sell(") == 1 and run.count("real_money.sell(") == 1 and run.index("ledger.sell(") < run.index("real_money.sell(") and run.count("real_money.follow(") == 1
    assert code["real_money.py"].count("_s.post(") == 2 and code["real_money.py"].count("_transfer(") == 2 and code["real_money.py"].count("_send(") == 3 and "import real_money" not in code["stops.py"] and "real_money.s" not in code["stops.py"]
def test_guide_says_when_main_sells():
    from bot import guide; c = load_config(); said = lambda on: guide.rules("main", {**c, "sell_early": dict(main_bot=on)})["steps"][-1][1]
    assert "it sells" in said(True) and "far ahead" in said(True) and "never sells early" in said(False)
BOTH = dict(cash=dict(on=True, at=1.205), early=dict(on=True, at=.5))
def bids(p, n=100): return dict(up=[(.99, 5)], down=[(round(1-p, 4), n)])
def test_selling_levels():
    from bot import selling as s; net = lambda p: p-fee(p); only = lambda k, at=None: {**s.START, k: dict(on=True, at=at or BOTH[k]["at"])}
    assert s.cash_at(.5, 1.205) == .62 and all(net(s.cash_at(c/100, 1.205)) >= 1.205*c/100 and net(s.cash_at(c/100, 1.205)-.01) < 1.205*c/100 for c in range(10, 82))
    assert s.cash_at(.85, 1.205) == .99 and s.cash_at(.97, 1.205) == .99 and s.cash_at(.994, 1.205) is None and s.cash_at(.6, 3) == .99      # out of reach: 99 cents, and never at a loss
    r = dict(side="up", cost=.5, contracts=10, result="", fee=0); go = lambda p, v=BOTH, r=r, left=5, n=100: (s.sale(r, bids(p, n), v, left) or {}).get("why")
    assert [go(p) for p in (.61, .62, .26, .25, .1)] == [None, "cash", None, "early", "early"] and go(.62, n=9) is None and go(.9, left=.05) is None and go(.9, r={**r, "result": "won"}) is None
    assert go(.9, only("early")) is None and go(.1, only("cash")) is None and go(.9, s.START) is None and go(.3, only("early", .6)) == "early" and go(.55, only("cash", 1.05)) == "cash"
    assert go(.62, r={**r, "fee": .175}) is None and go(.64, r={**r, "fee": .175}) == "cash" and s.sale({**r, "side": "down"}, dict(up=[(.38, 50)], down=[]), BOTH, 5)["price"] == .62      # the fee it paid to buy counts too
    assert s.sale(r, dict(up=[], down=[]), BOTH, 5) is None and s.sale({**r, "fee": .175}, bids(.25), BOTH, 5)["pnl"] == pytest.approx(10*(.25-fee(.25)-.5)-.175, abs=.01)
def test_selling_switches_are_saved_and_checked():
    from bot import selling as s, view; off = s.START
    assert all(s.level(k) == (dict(cash=off["cash"], early=dict(on=True, at=.5)) if k in ("ev", "wide") else off) for k, *_ in view.BOTS) and {*s.OWN} | {*s.books()} == {k for k, *_ in view.BOTS}
    s.save("solo", BOTH["cash"], dict(on=False, at=.4)); assert s.level("solo") == dict(cash=BOTH["cash"], early=dict(on=False, at=.4)) and s.word(s.level("solo")) == "1.205/0" and s.level("main") == off
    for bot, c, e in (("nobody", BOTH["cash"], BOTH["early"]), ("solo", dict(on=True, at=1), BOTH["early"]), ("solo", dict(on=1, at=1.2), BOTH["early"]), ("solo", BOTH["cash"], dict(on=True, at=1)), ("solo", BOTH["cash"], dict(on=True, at=float("nan"))), ("solo", BOTH["cash"], None), ("solo", dict(on=True, at=True), BOTH["early"])):
        with pytest.raises(ValueError): s.save(bot, c, e)
    for bad in ("[1]", "{", '{"solo": 3}', '{"solo": {"cash": {"on": true, "at": "2"}}}'): s.FILE.write_text(bad); assert s.level("solo") == off and s.level("ev")["early"]["on"]
def test_selling_keeps_the_records_and_shows_the_sale(monkeypatch, tmp_path):
    from bot import selling as s, solo, view; T = view.close_of("KXBTC15M-26DEC291745-45")-300; monkeypatch.setattr(solo, "CSV", tmp_path/"solo.csv")
    r = dict(ticker="KXBTC15M-26DEC291745-45", entered="2026-12-29T15:35:00-07:00", side="up", cost="0.75", contracts="10", fee="0.1313", result="", pnl="", gap="60", minutes_left="9"); R = [r]; read = dict(solo=lambda: R); asked = []; book = lambda p: lambda t: asked.append(t) or bids(p)
    assert s.look(T, read, book(.3)) == [] and not asked      # both switches off: it doesn't even ask
    s.save("solo", BOTH["cash"], BOTH["early"]); assert s.look(T, read, book(.5)) == [] and asked; x = s.look(T, read, book(.37)); assert len(x) == 1 and x[0]["why"] == "early" and x[0]["pnl"] == pytest.approx(10*(.37-fee(.37)-.75)-.1313, abs=.01)
    assert s.look(T, read, book(.2)) == [] and len(ledger.read(s.CSV)) == 1 and s.look(T+400, read, book(.2)) == [] and r["result"] == ""      # once, and its own record stays open
    y = s.apply("solo", R, s.sold())[0]; assert y["result"] == "sold" and y["would"] == "" and y["sold_why"] == "early" and s.apply("gold", R, s.sold())[0]["result"] == ""
    R[0] = {**r, "result": "won", "pnl": "2.37"}; y = s.apply("solo", R, s.sold())[0]; b = view.bet("solo", y, .75, 10, y["pnl"], .13); assert b["result"] == "sold" and b["would"] == "won" and b["held"] == 2.37 and b["pnl"] < 0 and b["sold"] == .37
    z = s.apply("solo", [{**R[0], "contracts": "20", "pnl": "4.74"}], s.sold())[0]; assert z["pnl"] == pytest.approx(x[0]["pnl"]+2.37, abs=.01)      # the half bought after the sale held
    s.page([dict(b, bot="solo")]); assert "| Solo bot | 1.205x (on) | 50% (on) | 1 |" in s.PAGE.read_text()
def test_selling_works_for_every_bot_kept_here(monkeypatch, tmp_path):
    from bot import chance, dip, every, gold, limit, predict, selling as s, side, solo, solofilter, view, winners; from bot.favorite import favorite
    import csv; mods = dict(chance=(chance, "TRADES"), dip=(dip, "CSV"), solo=(solo, "CSV"), filter=(solofilter, "CSV"), predict=(predict, "CSV"), every=(every, "CSV"), gold=(gold, "CSV"), winners=(winners, "CSV"), favorite=(favorite, "CSV"), limit=(limit, "CSV"), coinbase=(side, "CSV"))
    tick = "KXBTC15M-26DEC291745-45"; base = dict(ticker=tick, entered="2026-12-29T15:35:00-07:00", signal_at="2026-12-29T15:35:00-07:00", side="up", cost=.5, limit_price=.5, contracts=10, filled=10, limit_contracts=10, seconds_to_fill=5, fee=0, gap=1, minutes_left=9)
    for k, (m, a) in mods.items():
        p = tmp_path/f"{k}.csv"; monkeypatch.setattr(m, a, p); rows = [dict(base, test=t) for t in ("today", "coinbase", "late98", "middle")] if k == "coinbase" else [base]
        with open(p, "w", newline="") as f: w = csv.DictWriter(f, m.COLS, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    for k in s.books(): s.save(k, BOTH["cash"], BOTH["early"])
    asked = []; new = s.look(view.close_of(tick)-300, None, lambda t: asked.append(t) or bids(.7)); assert sorted(x["bot"] for x in new) == sorted(s.books()) and len(asked) == 1 and all(x["why"] == "cash" and x["pnl"] > 0 for x in new)
def test_main_sells_by_its_switches(monkeypatch):
    from bot import selling as s, view; t = dict(ticker="KXBTC15M-26DEC291745-45", side="up", cost=.75, contracts=10, fee=.1313, result=""); asked = []; monkeypatch.setattr(s.time, "time", lambda: view.close_of(t["ticker"])-300); monkeypatch.setattr(s.feeds, "book", lambda k: asked.append(k) or bids(.3))
    assert s.main_sale(t) is None and not asked; s.save("main", BOTH["cash"], BOTH["early"]); x = s.main_sale(t); assert x["why"] == "early" and x["price"] == .3; row = dict(dict.fromkeys(ledger.COLS, ""), **t); ledger.sell(row, x); assert row["sold_why"] == "early" and set(row) == set(ledger.COLS) and s.main_sale(row) is None
def test_guides_follow_the_switches():
    from bot import guide, selling as s, view; from bot.strategy import load_config; c = load_config(); text = lambda k: " ".join(b for _, b in guide.rules(k, c)["steps"])
    for k, *_ in view.BOTS:
        s.save(k, s.START["cash"], s.START["early"]); assert "cashes out" not in text(k); s.save(k, BOTH["cash"], BOTH["early"]); assert "gives back 1.205x" in text(k) and "50% of the price" in text(k) and "never sells early" not in text(k), k
def test_selling_button_is_for_the_owner_only():
    import http.client, json, threading; from bot import selling as s, view
    for H, want in ((view.Handler, 200), (view.Guest, 403)):
        srv = view.Server(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start(); port = srv.server_address[1]
        def post(body, **h):
            c = http.client.HTTPConnection("127.0.0.1", port); c.request("POST", "/selling", json.dumps(body), {"Host": f"localhost:{port}", "X-Bots": "1", **h}); return c.getresponse().status
        assert post(dict(bot="gold", **BOTH)) == want
        if want == 200: assert s.level("gold") == BOTH and post(dict(bot="gold", cash=dict(on=True, at=.5), early=BOTH["early"])) == 400 and post(dict(bot="gold")) == 400 and post(dict(bot="gold", **BOTH), Origin="http://evil.test") == 403
        srv.shutdown()
def ev_bet(tmp_path, monkeypatch):
    from bot import selling; selling.save("ev", BOTH["cash"], BOTH["early"])
    ev, d, rows, step, b = ev_world(tmp_path, monkeypatch); step(0); step(6); step(8, trades=[(7, "up", .60, 200)]); assert rows[0]["contracts"] == 8.33 and rows[0]["exit"] == "1.205/0.5"; return ev, d, rows, step, b
def test_ev_cashes_out_and_keeps_comparing(tmp_path, monkeypatch):
    from bot import selling
    ev, d, rows, step, b = ev_bet(tmp_path, monkeypatch); step(10, book=b(.73, .74)); assert not rows[0]["result"]; p = selling.cash_at(.6, 1.205); assert step(12, book=b(p, p+.01)) == [rows[0]] and rows[0]["result"] == "sold" and rows[0]["sold_price"] == p and rows[0]["sold_why"] == "cash" and set(rows[0]) == set(ev.COLS)
    assert rows[0]["pnl"] == pytest.approx(8.33*(p-fee(p)-.6), abs=.01) and rows[0]["pnl"] >= .2*8.33*.6; sold = dict(rows[0]); ev.save(rows)
    step(14, book=b(.28, .29)); step(16, trades=[(15, "up", .60, 500)]); assert len([r for r in rows if r["side"] == "up"]) == 1 and rows[0]["pnl"] == sold["pnl"] and rows[0]["sold_price"] == p and rows[0]["stop_price"] == .28      # sold once, no second bet on that side, and the half-price note goes on
    monkeypatch.setattr(ev.feeds, "result", lambda t: ("no", "49900")); ev.settle(rows[:1]); r = rows[0]; assert r["result"] == "sold" and r["would"] == "lost" and r["hold_pnl"] == -5.0 and r["stop_pnl"] == pytest.approx(8.33*(.28-.6-fee(.28)), abs=.01)
    z = ev.compare(rows[:1]); assert (z["n"], z["cashed"], z["cut"], z["did"], z["hold"]) == (1, 1, 0, r["pnl"], -5.0) and "It cashed out 1 and sold 0 early" in ev.PAGE.read_text()
    from bot import view; x = [y for y in view.bets({})[0] if y["bot"] == "ev"]; assert len(x) == 1 and x[0]["result"] == "sold" and x[0]["sold"] == p and x[0]["pnl"] > 0 > x[0]["held"] and "Held to the end" in view.bets({})[1]["ev"]
def test_ev_sells_at_half(tmp_path, monkeypatch):
    ev, d, rows, step, b = ev_bet(tmp_path, monkeypatch); step(10, book=b(.31, .32)); assert not rows[0]["result"]; step(12, book=b(.30, .31)); r = rows[0]; assert r["result"] == "sold" and r["sold_price"] == r["stop_price"] == .30 and r["pnl"] == pytest.approx(8.33*(.3-.6-fee(.3)), abs=.01)
    monkeypatch.setattr(ev.feeds, "result", lambda t: ("yes", "50100")); ev.settle(rows); assert r["stop_pnl"] == r["pnl"] and r["would"] == "won" and r["hold_pnl"] == pytest.approx(3.33, abs=.01)
def test_ev_takes_its_offer_down_before_it_sells(tmp_path, monkeypatch):
    from bot import selling; selling.save("ev", BOTH["cash"], BOTH["early"]); ev, d, rows, step, b = ev_world(tmp_path, monkeypatch); step(0); step(6); step(8, trades=[(7, "up", .60, 103)]); assert rows[0]["contracts"] == 3 and "up" in d.offers
    step(10, book=b(.80, .81)); assert not rows[0]["result"]; step(14, book=b(.80, .81), trades=[(10.2, "up", .60, 2)]); assert rows[0]["result"] == "sold" and rows[0]["contracts"] == 5 and "up" not in d.offers
def test_wide_ev_is_the_same_bot_further_under(tmp_path, monkeypatch):
    from bot import ev, view, real_money; from bot.ev_wide import wide, compare
    assert ev.RULE["edge"] == .005 and ev.RULE["keep"] == (.002, .02) and wide.RULE["edge"] == .025 and wide.RULE["keep"] == (.022, .04) and {k: v for k, v in wide.RULE.items() if k not in ("edge", "keep")} == {k: v for k, v in ev.RULE.items() if k not in ("edge", "keep")}
    assert [wide.offer_at(x) for x in (.605, .625, .3)] == [.58, .60, .27] and ev.offer_at(.605) == .60 and wide.CSV != ev.CSV and wide.PAGE != ev.PAGE and wide._now is not ev._now and wide in ev.TWINS and "wide" not in real_money.BOTS
    assert wide.settings(dict(ev_bot=dict(dollars_per_trade=9)))["dollars_per_trade"] == 5 and ev.settings(dict(ev_wide_bot=dict(enabled=True)))["enabled"] is False
    r = lambda at, pnl: dict(ticker=at, entered=f"2026-12-29T{at}:00:00-07:00", result="won", contracts=10, cost=.5, pnl=pnl, later=""); x = compare([r("20", 9), r("22", 1)], [r("21", 2)]); assert [y["profit"] for y in x] == [1, 2] and compare([r("20", 9)], []) == []
def test_both_ev_bots_run_on_the_same_prices(tmp_path, monkeypatch):
    from bot import ev; from bot.ev_wide import wide
    T = [1_800_000_000.]; asked = dict(book=0, trades=0); mk = dict(ticker="KXBTC15M-26DEC291745-45", target=50000, close_ts=T[0]+600)
    for b in (ev, wide): monkeypatch.setattr(b, "CSV", tmp_path/(b.KEY+".csv")); monkeypatch.setattr(b, "PAGE", tmp_path/(b.KEY+".md"))
    monkeypatch.setattr(ev, "load_config", lambda: dict(ev_bot=dict(enabled=True), ev_wide_bot=dict(enabled=True))); monkeypatch.setattr(wide, "load_config", lambda: {}); monkeypatch.setattr(ev.time, "time", lambda: T[0]); monkeypatch.setattr(ev.time, "sleep", lambda s: T.__setitem__(0, T[0]+s))
    monkeypatch.setattr(ev.feeds, "open_market", lambda: mk); monkeypatch.setattr(ev.feeds, "usual_move", lambda: 20); monkeypatch.setattr(ev.feeds, "coinbase", lambda: (50000, T[0])); monkeypatch.setattr(ev.feeds, "result", lambda t: (None, None))
    def book(t): asked["book"] += 1; return dict(up=[(.61, 100)], down=[(.40, 100), (.42, 50)])
    def trades(url, **k): asked["trades"] += 1; return dict(trades=[], cursor="")
    monkeypatch.setattr(ev.feeds, "book", book); monkeypatch.setattr(ev.feeds, "_get", trades)
    class Stop:
        n = 0
        def is_set(s): s.n += 1; return s.n > 8
    ev.run(Stop()); a, b = ev._now["offers"], wide._now["offers"]; assert {x["side"]: x["price"] for x in a} == dict(up=.60, down=.39) and {x["side"]: x["price"] for x in b} == dict(up=.58, down=.37) and asked["book"] == 8 and 0 < asked["trades"] < 8
def test_every_market_only_buys_cheap_enough():
    from bot import every, real_money; mk = dict(ticker="T", target=50000, close_ts=1e9); e = dict(move=30, basis=0., split=0.); o = every.settings({}); S = lambda up, down, e=e, gap=50, o=o: every.see(mk, 50000+gap, 30, dict(up=[(up, 900)] if up else [], down=[(down, 900)] if down else []), e, 14, o)
    assert o["most"] == .5 and every.settings(dict(every_bot=dict(min_multiplier=4)))["most"] == .25 and every.settings(dict(every_bot=dict(min_multiplier=0)))["most"] == .99 and every.called(o) == "2x or more" and "every" not in real_money.BOTS
    assert S(.7, .31)["pick"] == "down" and S(.31, .7)["pick"] == "up" and S(.51, .5)["pick"] == "down" and S(.51, .51)["pick"] is None and S(None, .3)["pick"] == "down" and S(None, .3)["chance"] is None and S(None, None)["pick"] is None
    assert S(.5, .5, None)["pick"] == "up" and S(.5, .5, None, -50)["pick"] == "down" and S(.5, .5, gap=300)["pick"] == "up" and S(.7, .31, o=every.settings(dict(every_bot=dict(min_multiplier=4))))["pick"] is None
def test_every_market_bets_in_each_market(tmp_path, monkeypatch):
    from bot import every, predict, view
    monkeypatch.setattr(every, "CSV", tmp_path/"e.csv"); monkeypatch.setattr(every, "OLD", tmp_path/"old.csv"); monkeypatch.setattr(every, "PAGE", tmp_path/"e.md"); monkeypatch.setattr(every, "_now", {}); monkeypatch.setattr(every, "load_config", lambda: dict(every_bot=dict(enabled=True))); monkeypatch.setattr(every, "stopped", lambda: False)
    a, b, c = "KXBTC15M-26DEC292315-15", "KXBTC15M-26DEC292330-30", "KXBTC15M-26DEC292345-45"; first = view.close_of(a); T = [first-600.]; names = {first+900*i: x for i, x in enumerate((a, b, c))}; F = every.feeds
    every.save([dict(dict.fromkeys(every.COLS, ""), ticker=a, side="up", rule="sure", cost=.96, contracts=10, entered="2026-12-29T23:05:00-07:00", minutes_left=5, fee=.03, eager="Normal")], every.OLD)      # a bet from before the change is settled, kept apart, and its market isn't bet again
    def open_market(): x = T[0]//900*900+900; return dict(ticker=names[x], target=50000, close_ts=x) if x in names else None
    monkeypatch.setattr(every.time, "time", lambda: T[0]); monkeypatch.setattr(every.time, "sleep", lambda s: T.__setitem__(0, T[0]+s)); monkeypatch.setattr(F, "open_market", open_market); monkeypatch.setattr(F, "usual_move", lambda: 50); monkeypatch.setattr(F, "coinbase", lambda: (50010, T[0])); monkeypatch.setattr(F, "book", lambda t: dict(up=[(.55, 500)], down=[(.46, 500)])); monkeypatch.setattr(F, "result", lambda t: ("yes", "50010") if T[0] > first+2700 else (None, None))
    def broken(mk): raise ValueError("no answer")
    monkeypatch.setattr(predict, "gather", broken); monkeypatch.setattr(predict, "_extras", {})
    class Stop:
        def is_set(s): return T[0] > first+2800
    every.run(Stop()); rows = every.ledger.read(every.CSV); assert [r["ticker"] for r in rows] == [b, c] and all(r["side"] == "down" and 13.9 < float(r["minutes_left"]) <= 14 and r["result"] == "lost" and r["eager"] == "2x or more" for r in rows) and every.missed(rows) == 0
    page = every.PAGE.read_text(); assert every.ledger.read(every.OLD)[0]["result"] == "won" and "| 2x or more | 2 | 0.0% |" in page and "| Any multiplier | 1 | 100.0% |" in page
def test_every_market_page_answer(monkeypatch):
    from bot import every; o = every.settings({}); s = every.see(dict(ticker="T", target=50000, close_ts=1e9), 50100, 30, dict(up=[(.80, 500)], down=[(.21, 500)]), None, 13.5, o); monkeypatch.setattr(every, "_now", dict(ticker="T", at=1e9-810, left=13.5, s=s)); x = every.known("T", 1e9-809, o)
    assert [y[0] for y in x["steps"]] == [True]*3 and "Down costs 21¢" in x["steps"][1][2] and "50¢ or less, which pays 2x or more" in x["steps"][1][3] and every.known("X", 1e9, o) is None and every.known("T", 1e9, o) is None

def coach_world(monkeypatch, tmp_path, days, better, now="Normal"):
    """The evidence check with made-up results: on each day the `better` setting makes about $3 more than any other."""
    from bot import coach, eager; import numpy as np, pandas as pd
    for k, v in dict(LOG="changes.csv", STATE="coach.json", PAGE="page.md").items(): monkeypatch.setattr(coach, k, tmp_path/v)
    monkeypatch.setattr(coach.chance, "LEARNED", tmp_path/"learned.json"); monkeypatch.setattr(coach.chance, "LOOKS", tmp_path/"looks.csv"); monkeypatch.setattr(eager, "FILE", tmp_path/"eager.json"); eager.save("all", eager.NAMES.index(now)); r = np.random.default_rng(1); D = [f"d{i}" for i in range(days)]
    def table(bot, d, cfg, days=None): return dict(days=D, bets={k: 9*len(D) for k in coach.options(bot, None)}, usd={k: np.repeat(r.normal(3 if k == better else 0, 3, (len(D), 1)), 2, 1) for k in coach.options(bot, None)})
    monkeypatch.setattr(coach, "table", table); monkeypatch.setattr(coach, "past", lambda cfg: {}); monkeypatch.setattr(coach, "fresh", lambda: pd.DataFrame(dict(a=[1]))); return coach, eager
def test_coach_changes_only_with_proof(monkeypatch, tmp_path):
    """It decides once a month, needs enough days, moves only its own two sliders, and leaves the Main bot to Sam."""
    coach, eager = coach_world(monkeypatch, tmp_path, 40, "Careful"); day = dt.date
    v = {r["bot"]: r["verdict"] for r in coach.review(day(2026, 12, 30))}; assert "start of next month" in v["dip"] and v["main"] == "Suggested to you" and not coach.LOG.exists() and set(eager.levels().values()) == {2}
    coach.review(day(2027, 1, 1)); log = ledger.read(coach.LOG); L = eager.levels(); assert [L[k] for k in ("chance", "dip")] == [1, 1] and [L[k] for k in ("main", "coinbase", "middle", "limit")] == [2]*4
    assert [(r["bot"], r["kind"]) for r in log] == [("chance", "changed"), ("main", "idea"), ("chance", "changed"), ("dip", "changed")] and "Bot updates" in coach.PAGE.read_text() and "nan" not in coach.PAGE.read_text()
    coach.review(day(2027, 1, 2)); assert len(ledger.read(coach.LOG)) == 4 and coach.known()["next"] == "2027-02-01" and len(coach.known()["rows"]) == 3
def test_coach_waits_and_keeps_off(monkeypatch, tmp_path):
    """Too few days, a slider the owner moved, or a bot that real bets follow: no change."""
    coach, eager = coach_world(monkeypatch, tmp_path, 29, "Careful"); coach.review(dt.date(2026, 12, 30)); v = coach.review(dt.date(2027, 1, 1)); assert set(eager.levels().values()) == {2} and all("Too early: 29 of 30 days" in r["verdict"] for r in v) and [r["kind"] for r in ledger.read(coach.LOG)] == ["changed", "same"]
    (tmp_path/"b").mkdir(); coach, eager = coach_world(monkeypatch, tmp_path/"b", 40, "Careful"); coach.review(dt.date(2026, 12, 20)); eager.save("dip", 3); coach.review(dt.date(2026, 12, 30)); monkeypatch.setattr(coach, "real", lambda b: b == "chance"); coach.review(dt.date(2027, 1, 1)); L = eager.levels()
    assert L["dip"] == 3 and L["chance"] == 2 and not coach.chance.LEARNED.exists(); coach.review(dt.date(2027, 2, 1)); assert eager.levels()["dip"] == 1 and eager.levels()["chance"] == 2
def test_coach_relearn(monkeypatch, tmp_path):
    """The monthly refresh stays close to the model it replaces, uses new looks, and a broken file falls back to the first model."""
    from bot import coach, chance; import csv, json
    monkeypatch.setattr(chance, "LOOKS", tmp_path/"looks.csv"); monkeypatch.setattr(chance, "LEARNED", tmp_path/"learned.json"); first = chance.weights(); a = coach.relearn(dt.date(2027, 1, 1)); assert a["markets"] > 16000 and a["new"] == 0 and a["until"] == "2026-12-31" and all(abs(chance.chance(z, 9, m, a["weights"])-chance.chance(z, 9, m, first)) < .02 for z in (-2, 0, 2) for m in (.2, .5, .8))
    with open(chance.LOOKS, "w", newline="") as f: w = csv.DictWriter(f, chance.LOOK); w.writeheader(); w.writerows(dict(ticker=f"T{i}", at=f"2026-12-{29+i//96}T{i%96//4:02}:{i%4*15:02}:01-07:00", minutes_left=9.98, gap=9, normal_moves=1, kalshi=.7, chance=.7, result="no") for i in range(192))
    b = coach.relearn(dt.date(2027, 1, 1)); assert b["new"] == 192 and chance.chance(1, 10, .7, b["weights"]) < chance.chance(1, 10, .7, a["weights"]) and coach.relearn(dt.date(2027, 9, 1)) is None
    chance.LEARNED.write_text(json.dumps(b)); assert chance.weights() == b["weights"]
    for bad in ("{", '{"weights": [1]}', '{"weights": null}', '{"weights": [1,2,3,4,5,6,"x"]}'): chance.LEARNED.write_text(bad); assert chance.weights() == first
def test_coach_play_matches_the_bots(monkeypatch, tmp_path):
    """What a setting would have done is worked out with the bots' own rules."""
    from bot import coach, eager, chance, side; import random, pandas as pd; from bot.strategy import decide, moves; r = random.Random(4); cfg = load_config(); cfg["late_rule"]["enabled"] = True; rows = []
    for i in range(1500): up = round(r.uniform(.03, .97), 2); rows.append(dict(ticker=f"T{i}", day="d", left=(k := r.randint(1, 14)), exact=float(k), gap=r.choice([1, -1])*r.uniform(1, 500), move=r.uniform(10, 60), up_cost=up, down_cost=round(1.01-up, 2), yes=r.random() < .5, chance=min(.99, max(.01, up+r.uniform(-.1, .1)))))
    d = coach.tidy(pd.DataFrame(rows)); T = lambda bot, how: len(coach.play(bot, d, cfg, how)); cfg["price"]["robinhood_offset"] = 0
    for lv in range(5):
        c = eager.rules(cfg, "main", lv); o = eager.edge(chance.settings(cfg), lv); say = lambda c, x: decide(c, 1e5+x["gap"], 1e5, x["exact"], x["up_cost"], x["down_cost"], x["move"])[0]
        edge = [r for r in rows if r["exact"] >= 1 and say(c, r)]; assert abs(T("main", lv)-len(edge)) == 0 and T("chance", lv) == sum(chance.choose(x["chance"], x["gap"], (1, x["up_cost"]), (1, x["down_cost"]), o)[0] is not None for x in rows)
    monkeypatch.setattr(chance, "LEARNED", tmp_path/"l.json"); assert [a for a, _ in coach.models()] == [""]; chance.LEARNED.write_text('{"history": [["2027-01-01", [1]], ["2027-02-01", [2]]]}'); assert [a for a, _ in coach.models()] == ["2027-02-01", "2027-01-01", ""]
    assert T("main", "early 10 to 8") < T("main", 2) < T("main", "early 11 to 5")
def test_favorite_waits_at_the_best_price():
    from bot import ev, real_money; from bot.favorite import favorite as fav, Desk
    T, o = 1_800_000_000., dict(dollars_per_trade=10); mk = dict(ticker="KXBTC15M-26DEC291745-45", target=50000, close_ts=T+600, move=20); B = lambda bid, n=100: dict(up=[(round(bid+.01, 2), 300)], down=[(round(1-bid, 2), n)])
    assert "favorite" not in real_money.BOTS and fav in ev.TWINS and "place" in vars(Desk) and ev.RULE["edge"] == .005 and "real_money" not in (ev.ROOT/"bot"/"favorite.py").read_text()
    def go(d, rows, t, b): return d.step(T+t, 50100, 0, b, rows, o)
    d, rows = Desk(mk), []; [go(d, rows, t, B(.78)) for t in (0, 2, 4, 6)]; f = d.offers["up"]; assert list(d.offers) == ["up"] and f["price"] == .78 and f["queue"] == 100 and f["want"] == 12.82
    go(d, rows, 8, B(.79)); assert f["end"] == float("inf"); go(d, rows, 10, B(.80)); assert f["end"] == T+10.5      # 1¢ away it stays, 2¢ away it comes down
    d.fetched = T+14; go(d, rows, 14, B(.80)); go(d, rows, 16, B(.80)); assert d.offers["up"]["price"] == .80
    sale = lambda i, n, p, t: d.trades.update({i: dict(at=T+t, taker_side="no", yes_price_dollars=str(p), no_price_dollars=str(round(1-p, 2)), count_fp=str(n))})
    sale("a", 100, .80, 18); assert go(d, rows, 20, B(.80)) == [] and rows == []      # only the line ahead of it was served
    sale("b", 5, .80, 21); go(d, rows, 22, B(.80)); assert len(rows) == 1 and rows[0]["contracts"] == 5 and rows[0]["cost"] == .80 and rows[0]["fee"] == 0
    sale("c", 1, .79, 23); go(d, rows, 24, B(.79)); assert rows[0]["contracts"] == 12.5 and not d.offers; [go(d, rows, t, B(.80)) for t in (26, 28)]; assert not d.offers      # one bet per market
    for b in (.69, .91, .5): d = Desk(mk); [go(d, [], t, B(b)) for t in (0, 2, 4, 6)]; assert not d.offers
    d = Desk(mk); [go(d, [], t, B(.22)) for t in (0, 2, 4, 6)]; assert list(d.offers) == ["down"] and d.offers["down"]["price"] == .77 and d.offers["down"]["queue"] == 300
    d = Desk({**mk, "close_ts": T+100}); [go(d, [], t, B(.8)) for t in (0, 2, 4, 6)]; assert not d.offers
def test_favorite_page(tmp_path, monkeypatch):
    from bot import view; from bot.favorite import favorite as fav
    monkeypatch.setattr(fav, "CSV", tmp_path/"f.csv"); monkeypatch.setattr(fav, "PAGE", tmp_path/"f.md"); fav.save([]); assert "| 0 |" in fav.PAGE.read_text()
    r = dict(dict.fromkeys(fav.COLS, ""), ticker="KXBTC15M-26DEC291745-45", entered="2026-12-29T15:35:00-07:00", side="up", btc=1, target=1, gap=50, minutes_left=9, fair=.785, cost=.78, contracts=10, offered=12.82, waited=5, fee=0, later=.8, result="won", pnl=2.2, eager="Normal")
    fav.save([r]); assert "+22.0¢" in fav.PAGE.read_text(); b = [x for x in view.bets({})[0] if x["bot"] == "favorite"]; assert len(b) == 1 and b[0]["pnl"] > 0
    import json; json.dumps(view.ev_signal({}, dict(close=1e9), 1e9-300, None, None, fav.RULE), allow_nan=False)
def poly_world():
    import datetime as dt; from bot import polymain as p, view
    tick = "KXBTC15M-26DEC291745-45"; close = view.close_of(tick); at = lambda left: dt.datetime.fromtimestamp(close-left).astimezone().isoformat(timespec="seconds")
    main = lambda **k: dict(ticker=tick, entered=at(600), rule="main", side="up", target="50000", gap="80", minutes_left="10", contracts="12.5", cost="0.8", fee="0.14", result="", pnl="", eager="Normal", need="60", **k); book = lambda up=.78, n=500: dict(up=[(up, n)], down=[(round(1.02-up, 2), n)])
    return p, close, main, book
def test_poly_copies_main_at_the_first_price_after_it():
    p, close, main, book = poly_world(); from bot import real_money; pics, asked = [], []; o = p.DEFAULTS; T = close-600
    d = p.Desk(lambda c: asked.append(c) or pics.pop(0), T-1000); rows, m = [], [main()]
    assert "poly" not in real_money.BOTS and "real_money" not in (p.ROOT/"bot"/"polymain.py").read_text() and o["fee_rate"] == .0695
    assert d.step(rows, [], T, o) == [] and not asked      # nothing to copy, so it doesn't ask
    pics[:] = [(T-12, T-10, book(.60)), (T+18, T+20, book())]; assert d.step(rows, m, T+2, o) == [] and rows == []      # that cheaper price is from before Main decided
    assert d.step(rows, m, T+10, o) == [] and len(asked) == 1      # the same picture isn't asked for again
    new = d.step(rows, m, T+21, o); assert asked == [close]*2 and new == rows and rows[0]["cost"] == .78 and rows[0]["contracts"] == 12.82 and rows[0]["waited"] == 18 and rows[0]["main_cost"] == "0.8" and abs(rows[0]["fee"]-12.82*.0695*.78*.22) < 1e-3 and rows[0]["minutes_left"] == 9.7
    assert d.step(rows, m, T+60, o) == [] and len(rows) == 1 and len(asked) == 2      # once per market
def test_poly_has_its_own_switches():
    from bot import selling; p, close, main, book = poly_world(); T, o = close-600, p.DEFAULTS; low = dict(up=[(.31, 999)], down=[(.70, 999)]); pics = [(T+5, T+5, book()), (T+70, T+70, low), (T+100, T+100, low)]; d = p.Desk(lambda c: pics.pop(0), T-1000); rows, m = [], [main()]; d.step(rows, m, T+6, o); assert len(rows) == 1 and not rows[0]["result"]
    d.step(rows, m, T+60, o); assert len(pics) == 2      # both off: it doesn't ask for another picture
    selling.save("poly", BOTH["cash"], BOTH["early"]); d.step(rows, m, T+72, o); r = rows[0]; want = .30 if r["side"] == "up" else .69; assert (r["result"], r["sold_why"]) == (("sold", "early") if float(want) <= float(r["cost"])/2 else ("", "")) and set(r) == set(p.COLS)
def test_poly_sells_when_main_sells_and_settles_on_polymarket(monkeypatch):
    import datetime as dt; p, close, main, book = poly_world(); T, o = close-600, p.DEFAULTS; pics = [(T+5, T+5, book())]; d = p.Desk(lambda c: pics.pop(0), T-1000); rows, m = [], [main()]; d.step(rows, m, T+6, o)
    m[0].update(result="sold", sold_at=dt.datetime.fromtimestamp(T+300).astimezone().isoformat()); pics[:] = [(T+290, T+290, book(.7)), (T+320, T+320, book(.52))]
    assert d.step(rows, m, T+301, o) == [] and rows[0]["result"] == ""; assert d.step(rows, m, T+322, o) == rows; r = rows[0]; n, f = 12.82, lambda x: .0695*x*(1-x)
    assert r["result"] == "sold" and r["sold_price"] == .5 and r["pnl"] == round(n*(.5-f(.5)-.78)-r["fee"], 2) and r["sold_left"] == 4.67      # 52¢ to buy, 50¢ to sell
    monkeypatch.setattr(p.feeds, "poly_result", lambda c: "yes"); assert not p.settle(rows, close+10) and p.settle(rows, close+90) and r["would"] == "won" and r["hold_pnl"] > 0 and r["result"] == "sold" and not p.settle(rows, close+200)
def test_poly_misses(monkeypatch):
    p, close, main, book = poly_world(); T, o = close-600, p.DEFAULTS; d = p.Desk(lambda c: (T+5, T+5, dict(up=[], down=[(.01, 9)])), T-1000); rows = []; assert d.step(rows, [main()], T+6, o) == []; d.step(rows, [main()], T+80, o); assert rows[0]["result"] == "missed" and rows[0]["why"] == p.EMPTY and p.bought(rows) == [] and not p.settle(rows, close+99)
    d = p.Desk(lambda c: None, T-1000); rows = []; d.step(rows, [main()], T+6, o); d.step(rows, [main()], T+80, o); assert rows[0]["why"] == p.OLD
    d = p.Desk(None, T+500); rows = []; assert d.step(rows, [main()], T+501, o) == [] and rows == []      # a bet from before this bot started
def test_poly_page_and_card(tmp_path, monkeypatch):
    import json, re; from bot import view, ledger; p, close, main, book = poly_world(); monkeypatch.setattr(p, "CSV", tmp_path/"p.csv"); monkeypatch.setattr(p, "PAGE", tmp_path/"p.md"); monkeypatch.setattr(ledger, "CSV", tmp_path/"m.csv"); p.save([])
    a = p.buy(main(), close-580, book(), p.DEFAULTS); b = {**dict.fromkeys(p.COLS, ""), **{k: v for k, v in main().items() if k in p.COLS}, "ticker": "KXBTC15M-26DEC291800-00", "main_cost": "0.99", "result": "missed", "why": p.EMPTY}
    assert p.known(a["ticker"], [main()], [])["phase"] == "price" and p.known(a["ticker"], [], [])["phase"] == "main" and p.known(b["ticker"], [], [b])["phase"] == "missed"; json.dumps(p.known(a["ticker"], [main()], [a]), allow_nan=False)
    ledger.settle(a, "yes"); ledger.write([dict(main(), result="won", pnl="2.36")]); p.save([a, b]); t = p.PAGE.read_text(); assert "| Polymarket | 1 | 78.0¢ |" in t and "| Kalshi (Main bot) | 1 | 80.0¢ |" in t and "missed 1 of Main's 2" in t
    out, versus, known = view.bets({}); x = [q for q in out if q["bot"] == "poly"]; assert len(x) == 1 and x[0]["main_price"] == .8 and x[0]["result"] == "won" and known["poly"]["profit"] > 0 and "same bets: +$" in versus["poly"]
def test_polymarkets_offers_and_answer(monkeypatch):
    from bot import feeds; import types; ans = lambda j, code=200, h={}: types.SimpleNamespace(status_code=code, headers=h, json=lambda: j); q = lambda p, n: dict(px=dict(value=p), qty=n)
    d = dict(state="MARKET_STATE_OPEN", transactTime="2026-12-31T19:19:42.5Z", offers=[q("0.58", "5"), q("0.57", "3")], bids=[q("0.55", "4"), q("0.56", "2")]); monkeypatch.setattr(feeds, "_poly", lambda path, **k: ans(dict(marketData=d), h={"Last-Modified": "Thu, 31 Dec 2026 19:19:45 GMT"}))
    taken, made, b = feeds.poly_book(1); assert made-taken == 2.5 and b == dict(up=[(.57, 3), (.58, 5)], down=[(.44, 2), (.45, 4)]); d["state"] = "MARKET_STATE_HALTED"; assert feeds.poly_book(1) is None
    for v, r in ((1, "yes"), (0, "no"), (.5, None), (None, None)): monkeypatch.setattr(feeds, "_poly", lambda path, **k: ans(dict(settlement=v))); assert feeds.poly_result(1) == r
    monkeypatch.setattr(feeds, "_poly", lambda path, **k: ans({}, 404)); assert feeds.poly_result(1) is feeds.poly_book(1) is None

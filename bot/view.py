"""A live page showing every pretend bot and every bet, at http://localhost:8777. It starts with the bot, or by itself with: uv run python -m bot view
It can change how eager each pretend bot is, and connect and switch real bets (bot/real_money.py). Only this computer and the owner's own devices can do that.
Other devices on the same Wi-Fi can look, if other_devices is on in config.yaml."""
import bisect, copy, datetime as dt, gzip, http.server, ipaddress, json, math, re, socket, statistics, threading, time, urllib.parse, webbrowser, zoneinfo
from . import accounts, ai, coach, eager, ev, every as every_bot, feeds, gold, guide, ledger, polymain, polymarket, predict, real_money, selling, solo, solofilter, stops, trend, winners
from .ev_wide import since, wide
from .favorite import favorite
from .chance import blocked, weights
from .strategy import ROOT, decide, fee, load_config, moves, needed, stopped
PORT, PAGE, MARKETS, BEAT = 8777, ROOT/"bot"/"view.html", ROOT/"data"/"view_markets.json", ROOT/"data"/"alive"
LINES = ROOT/"data"/"view_lines.json"      # the live chart so far, so a restart in the middle of a market keeps it
CANDLES = "https://api.exchange.coinbase.com/products/BTC-USD/candles"
BOTS = [("main", "Main bot", "Your rules, on Robinhood's price"), ("chance", "Chance bot", "Works out its own chance and buys when that beats the price"), ("coinbase", "Coinbase's price", "Your rules from 27 Dec, but on Coinbase's price instead of Robinhood's"),
        ("middle", "Middle price", "Your rules from 27 Dec, on the middle price of Kalshi's seven exchanges"), ("limit", "Limit orders", "Offers a price and waits, instead of buying at once"), ("dip", "Dip bot", "The main bot's pick, bought only after its price drops"), ("solo", "Solo bot", "The main rule at Normal, locked. The one that may run on its own one day"), ("filter", "Filtered Solo bot", "The Solo bot's rule, but a model has to agree the bet is worth its price"), ("predict", "Prediction bot", "Buys when its own chance beats the price. Tests the research loop's predictions"), ("ev", "Positive EV bot", "Offers a little under the fair price and waits, while Bitcoin is calm"), ("wide", "Wide EV bot", "The Positive EV bot, but it offers 2.5¢ under the fair price in place of 0.5¢"), ("favorite", "Favorite bot", "Waits at the best price on a side at 70 to 90¢, instead of buying at once"), ("every", "Every market bot", "Bets in every single market, but only at a high multiplier"), ("winners", "Winners bot", "Buys what Polymarket's steadiest winners hold on the same 15 minutes"), ("gold", "Gold bot", "The main rule on Kalshi's gold markets, not Bitcoin"), ("poly", "Polymarket bot", "The Main bot's bets, made on Polymarket at its prices")]
_lock, _live, _asked = threading.Lock(), {}, [0]      # the market on screen; when a page last asked
_new, _count = threading.Condition(), [1]      # goes up each time there are new prices, so a page can wait for them instead of asking again and again

def beat(): BEAT.touch()      # the bot does this every few seconds, so the page knows it's running

def close_of(ticker):
    """KXBTC15M-26DEC271600-00 closes at 4:00 PM New York time on 27 Dec 2026."""
    return dt.datetime.strptime(ticker.split("-")[1].title(), "%y%b%d%H%M").replace(tzinfo=zoneinfo.ZoneInfo("America/New_York")).timestamp()

def bet(bot, r, price, n, pnl, cost_fee, entered=None):
    result = r["result"] or "open"
    if bot == "limit" and not n: result = "not filled" if r["result"] or r["seconds_to_fill"] else "waiting"
    return dict(bot=bot, ticker=r["ticker"], at=feeds.iso(entered or r["entered"]), close=close_of(r["ticker"]), side=r["side"], rule=r.get("rule", ""), price=price, contracts=n, staked=n*price, fee=cost_fee,
                gap=float(r["gap"]), left=float(r["minutes_left"]), chance=float(r["chance"]) if r.get("chance") else None, edge=float(r["edge"]) if r.get("edge") else None, eager=eager.at(r), need=float(r["need"]) if r.get("need") else None, first=float(r["first_cost"]) if r.get("first_cost") else None, picked=feeds.iso(r["picked_at"]) if r.get("picked_at") else None, ahead=float(r["ahead"]) if r.get("ahead") else None, result=result, pnl=float(pnl or 0), sold=float(r["sold_price"]) if r.get("sold_price") else None, sold_left=float(r["sold_left"]) if r.get("sold_left") else None, sold_why=r.get("sold_why") or None, would=r.get("would") or None, held=float(r["hold_pnl"]) if r.get("hold_pnl") else None)

def paid(r, n="contracts", c="cost"): return float(r[n])*float(r[c]) if r.get(n) and r.get(c) else 10

def bets(cfg=None):
    """Every bet, sized by its bot's own account (bot/accounts.py), what each bot is compared with, and the accounts."""
    o = accounts.settings(load_config() if cfg is None else cfg); f = float; done = selling.sold(); early = lambda k, rows, pnl="pnl": selling.apply(k, rows, done, pnl); out = [bet("main", r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])) for r in ledger.read()]
    out += [bet("chance", r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])) for r in early("chance", ledger.read(ROOT/"data"/"chance_trades.csv"))]
    tests = ledger.read(ROOT/"data"/"rule_tests.csv"); out += [bet(r["test"], r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])) for k in ("coinbase", "middle") for r in early(k, [r for r in tests if r["test"] == k])]
    lim = ledger.read(ROOT/"data"/"limit_test.csv"); out += [{**bet("limit", r, f(r["limit_price"]), f(r["filled"] or 0), r["limit_pnl"], 0, r["signal_at"]), "paid": paid(r, "limit_contracts", "limit_price")} for r in early("limit", lim, "limit_pnl")]
    dips = ledger.read(ROOT/"data"/"dip_trades.csv"); out += [bet("dip", r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])) for r in early("dip", [r for r in dips if r["entered"]])]
    out += [bet("solo", r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])) for r in early("solo", ledger.read(ROOT/"data"/"solo_trades.csv"))]
    out += [bet("filter", r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])) for r in early("filter", ledger.read(solofilter.CSV))]
    out += [bet("predict", r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])) for r in early("predict", ledger.read(ROOT/"data"/"predict_trades.csv"))]
    out += [bet("every", r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])) for r in early("every", ledger.read(every_bot.CSV))]
    out += [bet("gold", r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])) for r in early("gold", ledger.read(gold.CSV))]
    out += [{**bet("winners", r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])), "on_up": int(r["on_up"]), "on_down": int(r["on_down"])} for r in early("winners", ledger.read(winners.CSV))]
    polys = polymain.bought(ledger.read(polymain.CSV)); out += [{**bet("poly", r, f(r["cost"]), f(r["contracts"]), r["pnl"], f(r["fee"])), "main_price": f(r["main_cost"]), "waited": f(r["waited"])} for r in polys]
    evs, wides = ledger.read(ev.CSV), ledger.read(wide.CSV); out += [{**bet(k, r, f(r["cost"]), f(r["contracts"]), r["pnl"], 0), "fair": f(r["fair"]), "waited": f(r["waited"]), "later": f(r["later"]) if r["later"] else None, "paid": paid(r, "offered"), "part": .5} for k, x in (("ev", evs), ("wide", wides)) for r in x]
    out += [{**bet("favorite", r, f(r["cost"]), f(r["contracts"]), r["pnl"], 0), "fair": f(r["fair"]), "waited": f(r["waited"]), "later": f(r["later"]) if r["later"] else None, "paid": paid(r, "offered")} for r in early("favorite", ledger.read(favorite.CSV))]
    copy = [r for r in tests if r["test"] == "today" and r["result"]]; alone = lambda x, k="pnl", n="contracts", c="cost", part=1: accounts.replay([dict(at=feeds.iso(r.get("entered") or r.get("signal_at") or r["picked_at"]), end=close_of(r["ticker"])-(60*f(r["sold_left"]) if k == "pnl" and r.get("sold_left") else 0), paid=paid(r, n, c), pnl=f(r[k] or 0), part=part) for r in x], o)[1]["profit"]; cash = lambda v: f"{'-' if v < 0 else '+'}${abs(v):,.2f}"
    versus = {"coinbase": f"Same rules on Robinhood's price: {cash(alone(copy))}",
              "limit": f"Buying at once on the same signals: {cash(alone([r for r in lim if r['result']], 'now_pnl', 'now_contracts', 'now_cost'))}", "dip": f"Buying all its picks at once: {cash(alone([r for r in dips if r['result']], 'now_pnl', '', ''))}"}
    known = {}
    for k, _, _ in BOTS:      # from here on every amount is what the bot's own account would have bet
        mine = [b for b in out if b["bot"] == k]; end = lambda b: None if b["result"] not in ("won", "lost", "sold") else b["close"]-60*(b["sold_left"] or 0) if b["result"] == "sold" else b["close"]
        scale, known[k] = accounts.replay([dict(at=b["at"], end=end(b), paid=b.pop("paid", b["staked"]), pnl=b["pnl"], part=b.pop("part", 1)) for b in mine], o)
        for b, s in zip(mine, scale): b.update({x: round(b[x]*s, 4) for x in ("contracts", "staked", "fee", "pnl", "held") if b[x] is not None})
    gone = [b for b in out if b["bot"] == "main" and b["result"] == "sold" and b["would"]]
    if gone: kept = sum(b["pnl"]-b["held"] for b in gone); versus["main"] = f"Sold {len(gone)} early. That made ${abs(kept):,.2f} {'more' if kept >= 0 else 'less'} than holding them"
    for k, x in (("ev", evs), ("wide", wides)):
        new = [r for r in x if r.get("exit") and not ledger.waiting(r)]; only = any(not r["exit"].startswith("0/") for r in new); z = [{**r, "held": ev.held(r)} for r in new]; z and versus.update({k: f"Since it can sell, {len(z)} bets: {cash(alone(z, 'pnl', 'offered', part=.5))}. Held to the end: {cash(alone(z, 'held', 'offered', part=.5))}"+(f". Only selling at half: {cash(alone(z, 'stop_pnl', 'offered', part=.5))}" if only else "")})
    if wides and "wide" not in versus: same = since(evs, min(feeds.iso(r["entered"]) for r in wides)); versus["wide"] = f"The Positive EV bot in the same time: {cash(alone(same, 'pnl', 'offered', part=.5))} from {len(same)} bets"
    both = polymain.together(polys, ledger.read())
    if both: versus["poly"] = f"The Main bot on Kalshi, same bets: {cash(alone([t for _, t in both]))}"
    mids = [r["entered"] for r in tests if r["test"] == "middle"]
    if mids: versus["middle"] = f"Same rules on Robinhood's price since it started: {cash(alone([r for r in copy if feeds.iso(r['entered']) >= feeds.iso(mids[0])-900]))}"
    return sorted(out, key=lambda b: b["at"]), versus, known

def keep_accounts():
    """The accounts in Obsidian, after each market."""
    try: c = load_config(); accounts.page(state()["bots"], accounts.settings(c)); selling.page(bets(c)[0])
    except Exception as e: print(f"  the accounts page: {type(e).__name__}: {e}", flush=True)      # never in the way of a bet

def candles(a, b):
    """Coinbase's price at the end of each minute from a to b."""
    x = feeds._get(CANDLES, granularity=60, start=int(a)-60, end=int(b)); return sorted([c[0]+60, float(c[4])] for c in x if a <= c[0]+60 <= b)

def market(ticker):
    """Target, result and BTC's path for one market. Finished markets are kept on disk."""
    with _lock: known = json.loads(MARKETS.read_text()) if MARKETS.exists() else {}
    if ticker in known: return known[ticker]
    m = feeds._get(f"{feeds.KALSHI}/markets/{ticker}")["market"]; end = feeds.iso(m["close_time"]); v = m.get("expiration_value")
    out = dict(ticker=ticker, target=float(m["floor_strike"]), close=end, result=m.get("result") or "", final=float(str(v).replace(",", "")) if v else None, path=candles(end-900, min(end, time.time())) if ticker.startswith("KXBTC") else feeds.kalshi_line(ticker, end-900)[::15])
    if out["result"] and len(out["path"]) >= 12:
        with _lock:
            known = json.loads(MARKETS.read_text()) if MARKETS.exists() else {}; known[ticker] = out
            tmp = MARKETS.with_suffix(".tmp"); tmp.write_text(json.dumps(known)); tmp.replace(MARKETS)
    return out

def signal(cfg, m, price, age, b, now, stop=None, most=1, whose="Robinhood"):
    """What a bot's rules say this second, and what is still missing. The yes or no comes from the same decide() the bots use."""
    from .paper import fill
    left = (m["close"]-now)/60; move = m.get("move") or 0; gap = price-cfg["price"]["robinhood_offset"]-m["target"]; side = "up" if gap > 0 else "down"; rules = []
    for name, r in (("main", cfg["main_rule"]), ("late", cfg["late_rule"])):
        if r["enabled"]: rules.append(dict(name=name, opens=m["close"]-60*r["max_minutes_left"], closes=m["close"]-60*r["min_minutes_left"], dollars=r["min_gap_dollars"], moves=r.get("min_gap_moves", 0),
                                           mult=r["min_multiplier"] if name == "main" else r["max_multiplier"], most=most))
    rules.sort(key=lambda r: r["opens"]); on = [r for r in rules if r["opens"] <= now <= r["closes"]]; later = [r for r in rules if r["opens"] > now]
    usd = cfg["money"]["dollars_per_trade"]; (nu, cu), (nd, cd) = fill(b["up"], usd), fill(b["down"], usd); n, cost = (nu, cu) if side == "up" else (nd, cd)
    price_ok = lambda r: bool(cost) and 0 < cost < 1 and cost <= most+1e-9 and (1/cost > r["mult"] if r["name"] == "main" else 1/cost <= r["mult"]); need = lambda r, x: needed(dict(min_gap_dollars=r["dollars"], min_gap_moves=r["moves"]), move, x)
    r = next((x for x in on if price_ok(x)), on[0] if on else later[0] if later else None); at = left if on else (m["close"]-r["opens"])/60 if r else 0
    problem = f"{whose}'s price is {age:.0f} seconds old" if age > cfg["safety"]["max_quote_age_seconds"] else "Nobody is selling on one side" if not b["up"] or not b["down"] else \
        "Kalshi's buy and sell prices are too far apart" if b["up"][0][0]+b["down"][0][0]-1 > cfg["safety"]["max_spread"] else "BTC's normal move isn't known yet" if not move else stop or ""
    go = None if problem or not cost or cost > most+1e-9 else decide(cfg, price, m["target"], left, cu, cd, move)[0]
    return dict(at=now, state="buy" if go else "wait" if on else "soon" if later else "over", side=side, gap=round(gap, 2), price=round(price, 2), cost=cost, contracts=n, stake=usd, fee=round(n*fee(cost), 2) if cost else 0, problem=problem, move=move,
                rule=r["name"] if r else "", need=round(need(r, at), 2) if r else None, limit=1/r["mult"] if r else None, price_ok=price_ok(r) if r else False, gap_ok=abs(gap) >= need(r, at) if r else False, opens=r["opens"] if r else None, closes=r["closes"] if r else None,
                rules=rules, offset=cfg["price"]["robinhood_offset"], most=most, dollars=r["dollars"] if r else 0, moves=r["moves"] if r else 0, left=round(at, 2))

def chance_signal(o, m, price, age, b, now, weights, stop=None):
    """The same for the chance bot, which looks once a minute, just after each full minute left."""
    from .chance import chance, choose, SPREAD, MAX_AGE
    from .paper import fill
    left = (m["close"]-now)/60; gap = price-m["target"]; move = m.get("move") or 0; side = "up" if gap > 0 else "down"; opens, closes = m["close"]-14*60, m["close"]-45
    problem = f"Coinbase's price is {age:.0f} seconds old" if age > MAX_AGE else "Nobody is selling on one side" if not b["up"] or not b["down"] else "Kalshi's buy and sell prices are too far apart" if b["up"][0][0]+b["down"][0][0]-1 > SPREAD+1e-9 else "BTC's normal move isn't known yet" if not move else stop or ""
    out = dict(at=now, kind="chance", state="soon" if now < opens else "over" if now > closes else "wait", side=side, gap=round(gap, 2), problem=problem, move=move, opens=opens, closes=closes, need=o["min_edge_cents"], cheapest=o["min_price_cents"], next_look=round((left-math.floor(left))*60 if left <= 14 else (left-14)*60, 1))
    if not b["up"] or not b["down"] or not move or left <= 0: return {**out, "chance": None, "cost": None, "edge": None}
    mid = (b["up"][0][0]+1-b["down"][0][0])/2; p = chance(moves(gap, move, left)*(1 if gap > 0 else -1), left, mid, weights); go, n, cost, p, edge, why = choose(p, gap, fill(b["up"], o["dollars_per_trade"]), fill(b["down"], o["dollars_per_trade"]), o)
    if go and out["state"] == "wait" and not problem: out["state"] = "buy"
    return {**out, "chance": round(p, 4), "cost": cost, "fee": fee(cost) if cost else 0, "edge": round(100*edge, 2) if edge is not None else None, "price_ok": bool(cost) and 100*cost > o["min_price_cents"], "edge_ok": edge is not None and edge*100 >= o["min_edge_cents"]}

def dip_signal(cfg, m, price, age, b, now, pick, stop=None):
    """The dip bot looks for the main bot's pick first (the same checks as the main bot), then waits for that side to get cheaper."""
    from . import dip
    from .paper import fill
    s = signal(dip.rules(cfg), m, price, age, b, now, stop); o = dip.settings(cfg); s["phase"] = "look"
    if not pick: return {**s, "state": "wait" if s["state"] == "buy" else s["state"]}      # a pick isn't a bet yet
    left = (m["close"]-now)/60; gap = price-cfg["price"]["robinhood_offset"]-m["target"]; n, cost = fill(b[pick["side"]], cfg["money"]["dollars_per_trade"]); ok = dip.ready(o, pick, gap, m.get("move"), left, cost); problem = s["problem"]
    return dict(s, phase="dip", side=pick["side"], cost=cost, contracts=n, first=float(pick["first_cost"]), picked=feeds.iso(pick["picked_at"]), below=round(float(pick["first_cost"])-o["min_drop_cents"]/100, 4), drop=o["min_drop_cents"], ahead=round(dip.ahead(pick["side"], gap, m["move"], left), 2) if m.get("move") and left > 0 else None, still=o["still_ahead_moves"],
                need=round(o["still_ahead_moves"]*(m.get("move") or 0)*math.sqrt(max(left, 0)), 2), closes=m["close"]-60*dip.LAST, state="over" if not ok["time_ok"] else "buy" if all(ok.values()) and not problem else "wait", **ok)

def solo_signal(o, m, price, age, b, now, stop=None):
    """The solo bot looks once a minute too. Its yes or no comes from the same checks the bot uses."""
    from . import solo
    from .paper import fill
    left = (m["close"]-now)/60; gap = price-m["target"]; side = "up" if gap > 0 else "down"; opens, closes = m["close"]-60*solo.RULE["first"], m["close"]-60*solo.RULE["last"]+15; t = solo.trends(m["minutes"], price, now) if len(m.get("minutes") or []) > 62 else None; n, cost = fill(b[side], o["dollars_per_trade"])
    problem = f"Coinbase's price is {age:.0f} seconds old" if age > solo.MAX_AGE else "Nobody is selling on one side" if not b["up"] or not b["down"] else "Kalshi's buy and sell prices are too far apart" if b["up"][0][0]+b["down"][0][0]-1 > solo.SPREAD+1e-9 else "BTC's past hour isn't known yet" if not t else stop or ""
    out = dict(at=now, kind="solo", state="soon" if now < opens else "over" if now > closes else "wait", side=side, gap=round(gap, 2), cost=cost, problem=problem, opens=opens, closes=closes, next_look=round((left-math.floor(left))*60 if left <= solo.RULE["first"] else (left-solo.RULE["first"])*60, 1), most=solo.RULE["most"], need=None, gap_ok=False, price_ok=False)
    if not t or left <= 0: return out
    c = solo.checks(gap, left, t, cost); go = solo.happy({**c, "time_ok": True})
    return {**out, "need": round(solo.RULE["ahead"]*t["move"]*math.sqrt(left), 2), "gap_ok": c["gap_ok"], "price_ok": c["price_ok"], "state": "buy" if go and out["state"] == "wait" and not problem else out["state"]}

def filter_signal(o, m, price, age, b, now, seen, stop=None):
    """The solo rule's checks, plus what the filter thinks. seen is solofilter.known(): the slow part of its latest look, and its answer if it gave one in this market."""
    s = {**solo_signal(o, m, price, age, b, now, stop), "kind": "filter", "said": (seen or {}).get("said"), "chance": None, "edge": None, "edge_ok": False}; left = (m["close"]-now)/60; go = s["state"] == "buy"
    if s["said"]: return {**s, "state": "over"}      # it asks once per market
    if seen and "push" in seen and left > 0 and s["cost"] and b["up"] and b["down"]:
        p = solofilter.chance(s["gap"], math.ceil(left), predict.middle(b), seen["e"], seen["push"]); p = p if s["side"] == "up" else 1-p; edge = p-s["cost"]-fee(s["cost"]); s.update(chance=round(p, 4), edge=round(100*edge, 2), edge_ok=edge > 0)
    return {**s, "state": "buy" if go and s["edge_ok"] else "wait" if go else s["state"]}

def predict_signal(o, m, price, age, b, now, e, stop=None):
    """The prediction bot, with the same sums it uses itself. e is the slow part of its latest look, or None before its first look at this market."""
    from .paper import fill
    left = (m["close"]-now)/60; gap = price-m["target"]; opens, closes = m["close"]-14*60, m["close"]-45; apart = predict.problem(b)
    out = dict(at=now, kind="predict", state="soon" if now < opens else "over" if now > closes else "wait", side="up" if gap > 0 else "down", gap=round(gap, 2), opens=opens, closes=closes, need=100*predict.EDGE, chance=None, cost=None, edge=None, edge_ok=False, price_ok=not apart,
               next_look=round((left-math.floor(left))*60 if left <= 14 else (left-14)*60, 1), problem=f"Coinbase's price is {age:.0f} seconds old" if age > predict.MAX_AGE else apart or (stop or "" if e else "Its first look at this market is still to come"))
    best = predict.choose(predict.chance(gap, math.ceil(left), predict.middle(b), e), *(fill(b[s], o["dollars_per_trade"]) for s in ("up", "down"))) if e and left > 0 and b["up"] and b["down"] else None
    if not best: return out
    side, n, cost, p, edge = best; ok = edge >= predict.EDGE
    return {**out, "side": side, "chance": round(p, 4), "cost": cost, "fee": fee(cost), "edge": round(100*edge, 2), "edge_ok": ok, "state": "buy" if ok and out["state"] == "wait" and not out["problem"] else out["state"]}

def ev_signal(o, m, now, e, stop=None, R=None):
    """What the positive EV bot has on offer. It reports this itself, so the page can't disagree with it. e is None if it hasn't looked in the past seconds."""
    R = R or ev.RULE; opens, closes = m["close"]-60*R["first"], m["close"]-60*R["last"]; e = e or dict(fair=None, problem="It hasn't looked at this market yet", calm=False, calm_at=None, jump=None, offers=[])
    return dict(at=now, kind="ev", state="soon" if now < opens else "over" if now > closes else "wait", opens=opens, closes=closes, first=R["first"], last=R["last"], over=R["over"], **{**{k: e[k] for k in ("fair", "calm", "calm_at", "jump", "offers")}, "problem": stop or e["problem"]})

def winners_signal(o, m, b, now, seen, stop=None):
    """What the followed wallets hold. The bot counts them itself, once a minute, and the page shows that count."""
    from .paper import fill
    R = winners.RULE; opens, closes = m["close"]-60*R["first"], m["close"]-60*R["last"]+15; up, down = (seen["up"], seen["down"]) if seen else (None, None); lean = seen and winners.lean(up, down); side = lean or ("up" if (up or 0) >= (down or 0) else "down"); n, cost = fill(b[side], o["dollars_per_trade"])
    apart = "Nobody is selling on one side" if not b["up"] or not b["down"] else "Kalshi's buy and sell prices are too far apart" if b["up"][0][0]+b["down"][0][0]-1 > winners.SPREAD+1e-9 else ""; ok = bool(cost) and .02 < cost < .98 and not apart
    problem = stop or (seen or {}).get("problem") or apart or ("" if winners._now.get("best") else "It is still adding up who won"); state = "soon" if now < opens else "over" if now > closes else "wait"
    return dict(at=now, kind="winners", state="buy" if state == "wait" and lean and ok and not problem else state, side=side, up=up, down=down, need=R["need"], lean_ok=bool(lean), price_ok=ok, cost=cost, problem=problem, opens=opens, closes=closes)

def signals(cfg, m, rh, cb, b, now, mid=None):
    """Every bot's view of this second. rh, cb and mid are (price, age in seconds)."""
    from . import chance, dip, limit, paper, side, solo
    today, halt = dt.date.today(), "The STOP file is on" if stopped() else None; mine = paper.blocked(cfg, [t for t in ledger.read() if t["ticker"] != m["ticker"]], today)
    fixed = lambda rules: dict(copy.deepcopy(rules), money=dict(cfg["money"], dollars_per_trade=side.STAKE), safety=dict(max_quote_age_seconds=side.MAX_AGE, max_spread=side.SPREAD))
    out = dict(main=signal(eager.rules(cfg, "main"), m, *rh, b, now, halt or mine and f"The bot has hit its {mine}"), limit=signal(eager.rules(limit.test_config(cfg), "limit"), m, *rh, b, now, halt))
    dips = ledger.read(dip.CSV); why = paper.blocked(cfg, [r for r in dips if r["entered"] and r["ticker"] != m["ticker"]], today)
    out["dip"] = dip_signal(cfg, m, *rh, b, now, next((r for r in dips if r["ticker"] == m["ticker"]), None), halt or why and f"The bot has hit its {why}")
    o = ev.settings(cfg); why = None if halt else chance.blocked(o, [r for r in ledger.read(ev.CSV) if r["ticker"] != m["ticker"]], today); out["ev"] = ev_signal(o, m, now, ev.known(m["ticker"]), halt or why and f"The bot has hit its {why}")
    o = wide.settings(cfg); why = None if halt else chance.blocked(o, [r for r in ledger.read(wide.CSV) if r["ticker"] != m["ticker"]], today); out["wide"] = ev_signal(o, m, now, wide.known(m["ticker"]), halt or why and f"The bot has hit its {why}")
    o = favorite.settings(cfg); why = None if halt else chance.blocked(o, [r for r in ledger.read(favorite.CSV) if r["ticker"] != m["ticker"]], today); out["favorite"] = ev_signal(o, m, now, favorite.known(m["ticker"]), halt or why and f"The bot has hit its {why}", favorite.RULE)
    o = winners.settings(cfg); why = None if halt else chance.blocked(o, [r for r in ledger.read(winners.CSV) if r["ticker"] != m["ticker"]], today); out["winners"] = winners_signal(o, m, b, now, winners.known(m["ticker"]), halt or why and f"The bot has hit its {why}")
    out["poly"] = polymain.known(m["ticker"], ledger.read(), ledger.read(polymain.CSV), halt)
    if mid: out["middle"] = signal(eager.rules(fixed(side.RULES), "middle"), m, *mid, b, now, halt, whose="One exchange")
    elif m.get("middle"): out["middle"] = signal(eager.rules(fixed(side.RULES), "middle"), m, m["middle"][-1][1], 0, b, now, "Fewer than 5 of the 7 exchanges have a fresh price")
    if cb:
        out["coinbase"] = signal(eager.rules(fixed(side.RULES), "coinbase"), m, *cb, b, now, halt, whose="Coinbase"); o = eager.edge(chance.settings(cfg)); why = None if halt else chance.blocked(o, [r for r in ledger.read(chance.TRADES) if r["ticker"] != m["ticker"]], today, "chance")
        out["chance"] = chance_signal(o, m, *cb, b, now, weights(), halt or why and f"The bot has hit its {why}" )
        o = solo.settings(cfg); why = None if halt else chance.blocked(o, [r for r in ledger.read(solo.CSV) if r["ticker"] != m["ticker"]], today, "solo"); out["solo"] = solo_signal(o, m, *cb, b, now, halt or why and f"The bot has hit its {why}")
        o = solofilter.settings(cfg); why = None if halt else chance.blocked(o, [r for r in ledger.read(solofilter.CSV) if r["ticker"] != m["ticker"]], today); out["filter"] = filter_signal(o, m, *cb, b, now, solofilter.known(m["ticker"]), halt or why and f"The bot has hit its {why}")
        o = predict.settings(cfg); why = None if halt else chance.blocked(o, [r for r in ledger.read(predict.CSV) if r["ticker"] != m["ticker"]], today, "predict"); out["predict"] = predict_signal(o, m, *cb, b, now, predict.known(m["ticker"]), halt or why and f"The bot has hit its {why}")
    return out

def track(m, now):
    """Adds Coinbase's latest price to its line. If nobody was watching for a while, Coinbase's own minute prices fill the hole. Robinhood has no such history, so its line just has a gap."""
    p, at = feeds.coinbase(); m["coinbase_at"] = at; line = m["coinbase"]; since = line[-1][0] if line else m["close"]-900
    if now-since > 90: line = line+[c for c in candles(since+1, now-1)]
    m["coinbase"] = line+[[round(now, 1), round(p, 2)]]

def track_kalshi(m):
    """Kalshi's own line comes with its history, so it's always complete. Every third second is plenty for the chart."""
    line = feeds.kalshi_line(m["ticker"], m["close"]-900); m["kalshi"] = line[:-1][::3]+line[-1:]

def track_source(key):
    """Follows one of the exchanges behind Kalshi's price. Each has its own loop, so a slow one can't hold up the others or the signal."""
    pace = 1
    while True:
        m = _live.get("market"); now = time.time(); rest = 0
        if m and now < m["close"]:
            try: add_price(m, key, feeds.source(key), now); m["sources_off"][key] = False
            except Exception as e:
                m["sources_off"][key] = True; rest = feeds.told_to_wait(e)
                if isinstance(e, feeds.Stuck): cut_flat(m, key)
                if rest: pace = min(6, pace*2)      # it said we ask too often, so ask less often from now on
        time.sleep(rest or pace*(1 if not m else 2 if now-_asked[0] < 20 else 8))

def cut_flat(m, key):
    """Takes the flat end off a stuck exchange's line, so it stops where the price was last real."""
    line = m["sources"][key]; n = len(line)
    while n > 1 and line[n-2][1] == line[-1][1]: n -= 1
    if n < len(line): m["sources"][key] = line[:n]

def add_price(m, key, price, now):
    line = m["sources"][key]; since = line[-1][0] if line else m["close"]-900
    if now-since > 90:
        try: line = line+feeds.source_history(key, since+1, now-1)
        except Exception: pass      # the hole stays a hole
    m["sources"][key] = line+[[round(now), round(price, 2)]]

def track_poly():
    """What Up and Down cost on Polymarket's US app, for the graph only: the Polymarket bot reads its own prices. It has its own loop, so it can't hold up anything else. A new price comes every 30 seconds."""
    while True:
        m, rest = _live.get("market"), 10
        if m and time.time() < m["close"]:
            try: add_poly(m); m["poly_trouble"] = ""
            except Exception as e: m["poly_trouble"] = "Polymarket isn't answering"; rest = max(30, feeds.told_to_wait(e))
        time.sleep(rest)

def add_poly(m):
    p, line = feeds.polymarket(m["close"]), m["poly"]; last = line[-1][0] if line else m["close"]-900; now = time.time()
    if p and p[0] <= m["close"]-900: p = None      # made before this market began
    if (p[0] if p else now)-last > 75 and now-m.get("poly_asked", 0) > 30:      # nobody was watching, or it doesn't show its offers yet: its own minute prices fill the hole
        m["poly_asked"] = now; line = line+[x for x in feeds.polymarket_history(m["close"]) if x[0] > last+5 and (not p or x[0] < p[0]-5)]
    if p and (not line or p[0] > line[-1][0]): line = line+[p]
    m["poly"] = line

FAR = .002      # 0.2% of the price, about $100
def average(m, now):
    """The exchanges behind Kalshi's price, put together every 2 seconds. -> (their average, the middle one of them, the average to show), each [[time, price]]. Needs at least 5 of the 7.
    The one to show leaves out an exchange that is far from the middle: on 31 Dec Gemini was about $300 off. The plain one is only for the Dip bot's notes."""
    lines = [L for L in (m["coinbase"], *m["sources"].values()) if L]; keys = [[p[0] for p in L] for L in lines]; mean, middle, shown = [], [], []
    def at(L, K, t):
        i = bisect.bisect_right(K, t)-1
        if i < 0: return None
        if i+1 < len(K): a, b = L[i], L[i+1]; return a[1]+(b[1]-a[1])*(t-a[0])/(b[0]-a[0]) if b[0]-a[0] <= 65 else None
        return L[i][1] if t-K[i] <= 25 else None
    start = math.ceil(m["close"]-900)
    for t in [*range(start, int(now), 2), now]:
        v = [p for L, K in zip(lines, keys) if (p := at(L, K, t)) is not None]
        if len(v) >= 5: mid = statistics.median(v); near = [p for p in v if abs(p-mid) <= FAR*mid] or [mid]; mean.append([round(t, 1), round(sum(v)/len(v), 2)]); middle.append([round(t, 1), round(mid, 2)]); shown.append([round(t, 1), round(sum(near)/len(near), 2)])
    return mean, middle, shown

def new_market(o):
    m = dict(ticker=o["ticker"], target=o["target"], close=o["close_ts"], path=[], coinbase=[], kalshi=[], kalshi_trouble="", sources={k: [] for k in feeds.SOURCES}, sources_off={}, up=None, down=None, move=0, move_at=0, trouble="",
             average=[], middle=[], minutes=[], mids=[], tape=[], tape_id=0, events=[], odds=[], poly=[], poly_trouble="", ai=None, ai_line=[], ai_seen=[math.ceil(r["minutes_left"]) for r in ai.waiting()["looks"] if r["ticker"] == o["ticker"]])
    try: old = json.loads(LINES.read_text())
    except (OSError, ValueError): old = {}
    if old.get("ticker") and old["ticker"] != m["ticker"]: keep_prices(old)
    if old.get("ticker") == m["ticker"]: m.update(path=old["path"], coinbase=old["coinbase"], sources={k: old["sources"].get(k, []) for k in feeds.SOURCES}, events=old.get("events", []), ai_line=old.get("ai_line", []), odds=old.get("odds", []), poly=old.get("poly", []))
    return m

def keep_prices(old):
    """Every finished market's price lines stay in data/prices, one small file each, so later tests can use all seven exchanges, Robinhood and Kalshi's line. python: json.load(gzip.open(file))"""
    try:
        p = LINES.parent/"prices"/f"{old['ticker']}.json.gz"; p.parent.mkdir(exist_ok=True); tmp = p.with_suffix(".tmp"); tmp.write_bytes(gzip.compress(json.dumps(old).encode())); tmp.replace(p)
    except OSError as e: print(f"  couldn't save the past market's prices: {e}", flush=True)

def keep_lines(m):
    tmp = LINES.with_suffix(".tmp"); tmp.write_text(json.dumps({k: m[k] for k in ("ticker", "target", "close", "path", "coinbase", "sources", "kalshi", "events", "ai_line", "odds", "poly")})); tmp.replace(LINES)

def follow():
    """Follows the open market from start to end, so both lines are there when you open the page. Faster while a page is open."""
    saved = 0
    while True:
        m = _live.get("market")
        try:
            now = time.time()
            if not m or now >= m["close"]:
                if m: keep_lines(m)      # its last few seconds too
                o = feeds.open_market(); _live["signals"] = {}
                m = _live["market"] = new_market(o) if o else None
            if m:
                try: track(m, time.time()); m["trouble"] = ""
                except Exception: m["trouble"] = "Coinbase isn't answering"      # the signal only needs Robinhood and Kalshi's order book, so carry on
                try: track_kalshi(m); m["kalshi_trouble"] = ""
                except Exception: m["kalshi_trouble"] = "Kalshi's price isn't answering"
                p, at = feeds.robinhood(); now = time.time(); m["path"] = m["path"]+[[round(now, 1), round(p, 2)]]
                if now-m["move_at"] > 60: m["minutes"] = feeds.minutes(); m["move"] = feeds.usual_move(m["minutes"]); m["move_at"] = now
                b = feeds.book(m["ticker"]); now = time.time(); cfg = load_config()
                m["up"], m["down"] = (b[s][0][0] if b[s] else None for s in ("up", "down")); m["odds"] = m["odds"]+[[round(now, 1), m["up"], m["down"]]]
                whole, m["middle"], m["average"] = average(m, now); m["average_all"] = whole[-1:]
                try: new, m["tape_id"] = feeds.trades(m["tape_id"]); m["tape"] = [x for x in m["tape"]+new if x[0] > now-120]
                except Exception: pass      # the AI does without it for a moment
                try: ai.watch(m, b, now)
                except Exception as e: m["ai"] = dict(at=now, problem="Something went wrong, trying again"); print(f"  AI: {type(e).__name__}: {e}", flush=True)
                _live["signals"] = signals(cfg, m, (p, now-at), (m["coinbase"][-1][1], now-m["coinbase_at"]) if m.get("coinbase_at") else None, b, now, (q[0], now-q[1]) if (q := feeds.middle(ask=False))[0] else None)
        except Exception as e: _live["problem"] = f"{type(e).__name__}"
        else: _live.pop("problem", None)
        if m and time.time()-saved > 5:
            try: keep_lines(m); saved = time.time()
            except OSError: pass
        with _new: _count[0] += 1; _new.notify_all()
        time.sleep(1.2 if time.time()-_asked[0] < 20 else 5)

def hidden(cfg):
    """The bots the page tucks away. They run as before. The Main bot, and the bot real bets follow, always show."""
    return set(cfg.get("hidden_bots") or [])-{"main", real_money.following()}

def state():
    _asked[0] = time.time(); c = load_config(); every, versus, known = bets(c); seen = BEAT.stat().st_mtime if BEAT.exists() else 0; on = seen > time.time()-60; o = c.get("rule_tests") or {}
    running = dict(main=True, chance=(c.get("chance_bot") or {}).get("enabled"), limit=(c.get("limit_test") or {}).get("enabled"), coinbase=o.get("enabled") and o.get("coinbase_price"), middle=o.get("enabled") and o.get("middle_price"), dip=(c.get("dip_bot") or {}).get("enabled"), solo=(c.get("solo_bot") or {}).get("enabled"), filter=(c.get("filter_bot") or {}).get("enabled"), predict=(c.get("predict_bot") or {}).get("enabled"), ev=(c.get("ev_bot") or {}).get("enabled"), wide=(c.get("ev_wide_bot") or {}).get("enabled"), favorite=(c.get("favorite_bot") or {}).get("enabled"), winners=(c.get("winners_bot") or {}).get("enabled"), gold=(c.get("gold_bot") or {}).get("enabled"), every=(c.get("every_bot") or {}).get("enabled"), poly=(c.get("polymarket_bot") or {}).get("enabled"))
    level = eager.levels(); names = []; m = _live.get("market"); a, b = c["main_rule"], c["late_rule"]; span = lambda r: [r["max_minutes_left"], r["min_minutes_left"]]; frozen = [[11, 8]]
    tucked = hidden(c); windows = dict(main=[span(r) for r in (a, b) if r["enabled"]], chance=[[14, 0.75]], coinbase=frozen, middle=frozen, limit=frozen, dip=[[a["max_minutes_left"], 1 if ((_live.get("signals") or {}).get("dip") or {}).get("phase") == "dip" else a["min_minutes_left"]]], solo=[[11, 7.75]], filter=[[11, 7.75]], predict=[[14, 0.75]], ev=[[ev.RULE["first"], ev.RULE["last"]]], wide=[[wide.RULE["first"], wide.RULE["last"]]], favorite=[[favorite.RULE["first"], favorite.RULE["last"]]], every=[[14, 0]], winners=[[winners.RULE["first"], winners.RULE["last"]-.25]], gold=[[gold.RULE["first"], gold.RULE["last"]-.25]], poly=[span(r) for r in (a, b) if r["enabled"]])
    for k, name, what in BOTS:
        d = [x for x in every if x["bot"] == k and x["result"] in ("won", "lost", "sold")]; n = len(d); split = {}
        for x in d: z = split.setdefault(x["eager"], dict(n=0, judged=0, won=0, profit=0)); z["n"] += 1; z["judged"] += x["rule"] != "late"; z["won"] += x["rule"] != "late" and ledger.made(x); z["profit"] = round(z["profit"]+x["pnl"], 4)
        gone = [x for x in d if x["result"] == "sold" and x["would"]] if k not in ("main", "ev", "wide") else []; kept = sum(x["pnl"]-x["held"] for x in gone)
        safe = [x for x in d if x["rule"] == "late"]; rest = [x for x in d if x["rule"] != "late"]
        names.append(dict(key=k, late=f"The win rate leaves out {len(safe)} old late bet{'s' * (len(safe) > 1)} that paid under 1.2x. {'They' if len(safe) > 1 else 'It'} made {'-' if sum(x['pnl'] for x in safe) < 0 else '+'}${abs(sum(x['pnl'] for x in safe)):,.2f}, which is part of the profit" if safe else "", selling=selling.level(k), sold=f"Sold {len(gone)} early. That made ${abs(kept):,.2f} {'more' if kept >= 0 else 'less'} than holding them" if gone else "", name=name, what=what, on=bool(running[k]), hidden=k in tucked, versus=versus.get(k, "") if n and (k in ("main", "poly") or set(split) == {"Normal"}) else "", eager=level.get(k, 0), choices=eager.choices(k, c) if k in level else predict.CHOICES if k == "predict" else solofilter.CHOICES if k == "filter" else ev.CHOICES if k == "ev" else wide.CHOICES if k == "wide" else favorite.CHOICES if k == "favorite" else winners.CHOICES if k == "winners" else gold.CHOICES if k == "gold" else polymain.CHOICES if k == "poly" else [dict(every_bot.CHOICES[0], name=every_bot.called(every_bot.settings(c)))] if k == "every" else solo.CHOICES, split=split, guide=guide.rules(k, c, level.get(k), known[k]["bet"]*(.5 if k in ("ev", "wide") else 1)), account=known[k], windows=windows[k], finished=n, judged=len(rest), won=sum(ledger.made(b) for b in rest), profit=round(sum(b["pnl"] for b in d), 4),
                          needed=ledger.needed(rest, statistics.mean(b["price"]+(0 if k in ("limit", "ev", "wide", "favorite") else polymain.charge(b["price"], polymain.settings(c)) if k == "poly" else fee(b["price"])) for b in rest)) if rest else None))
    halt = "The STOP file is on" if stopped() else None; o = gold.settings(c); why = None if halt else blocked(o, [r for r in ledger.read(gold.CSV) if r["ticker"] != gold._now.get("ticker")], dt.date.today()); shiny, seen_gold = gold.known(halt or why and f"The bot has hit its {why}")
    watched = None
    if m and stops.sells(c):
        held = next((t for t in ledger.read()[::-1] if t["ticker"] == m["ticker"]), None); p = m["coinbase"][-1] if m["coinbase"] else (0, None)
        watched = held and stops.watching(held, next((r for r in ledger.read(stops.CSV)[::-1] if r["ticker"] == m["ticker"]), None), m.get("move"), p[1], p[0], time.time(), m["close"])
    return dict(now=time.time(), selling=watched, trend=trend.known(m, time.time()), n=_count[0], gold=shiny, stops=dict(stops.summary(), sells=stops.sells(c) and stops.SELL) if stops.on(c) else None, running=on, seen=seen, stopped=stopped(), market=m and {k: v for k, v in m.items() if k not in ("poly_asked", "minutes", "mids", "tape", "ai_was")}, exchanges=[["coinbase", "Coinbase"]]+[[k, x[0]] for k, x in feeds.SOURCES.items()], signals={**(_live.get("signals") or {}), **(dict(gold=seen_gold) if seen_gold else {}), **(dict(every=x) if m and (x := every_bot.known(m["ticker"], time.time(), every_bot.settings(c), "The STOP file is on" if stopped() else None)) else {})}, problem=_live.get("problem"), accounts=accounts.settings(c), bots=names, bets=every)

def sharing():
    try: return bool((load_config().get("other_devices") or {}).get("can_look"))
    except Exception: return False      # a half-saved config.yaml closes it

def names():
    """Where other devices find this Mac: its address on the Wi-Fi, which can change, and its name, which doesn't."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try: s.connect(("192.0.2.1", 9)); ip = s.getsockname()[0]      # sends nothing, only asks which address would be used
        except OSError: ip = None
    return ip, socket.gethostname().split(".")[0]+".local"

class Handler(http.server.BaseHTTPRequestHandler):
    look_only = False
    def local(self): return (self.headers.get("Host") or "").split(":")[0] in ("localhost", "127.0.0.1")      # other websites can't reach it by renaming themselves
    def do_POST(self):
        """Moves one eagerness slider, or presses a button of the real bets. The extra header and the origin check stop other websites from doing it."""
        came, size = self.headers.get("Origin"), self.headers.get("Content-Length") or ""; mine = came is None or urllib.parse.urlparse(came).netloc == self.headers.get("Host")
        if not self.local() or not mine or self.headers.get("X-Bots") != "1": return self.send_error(403)
        if self.path not in ("/eager", "/selling", "/real", "/poly") or not size.isdigit() or int(size) > (200 if self.path in ("/eager", "/selling") else 8000): return self.send_error(400)
        if self.path == "/selling":
            try: j = json.loads(self.rfile.read(int(size))); x = selling.save(j["bot"], j["cash"], j["early"])
            except (ValueError, KeyError, TypeError): return self.send_error(400)
            print(f"  selling: {j['bot']} is now {selling.word(x) or 'off'}", flush=True); return self.reply(json.dumps(x).encode())
        if self.path != "/eager":
            try: j = json.loads(self.rfile.read(int(size))); assert isinstance(j, dict)
            except (ValueError, AssertionError): return self.send_error(400)
            return self.reply(json.dumps((real_money if self.path == "/real" else polymarket).press(j)).encode())
        try: j = json.loads(self.rfile.read(int(size))); x = eager.save(j["bot"], j["level"])
        except (ValueError, KeyError, TypeError): return self.send_error(400)
        print(f"  eagerness: {j['bot']} is now {eager.NAMES[j['level']]}", flush=True); self.reply(json.dumps(x).encode())
    def do_GET(self):
        if not self.local(): return self.send_error(403)
        u = urllib.parse.urlparse(self.path)
        try:
            if u.path == "/": return self.reply(PAGE.read_bytes(), "text/html; charset=utf-8")
            if u.path == "/state":
                after = urllib.parse.parse_qs(u.query).get("after", [""])[0]; _asked[0] = time.time()
                with _new: _new.wait_for(lambda: str(_count[0]) != after, 2.5)
                return self.reply(json.dumps(dict(state(), look_only=self.look_only, link=link(), **({} if self.look_only else dict(real=real_money.state(), poly_key=polymarket.state())))).encode())
            if u.path == "/ai": return self.reply(json.dumps(dict(ai.mind()["summary"], updates=coach.known())).encode())
            if u.path == "/market":
                t = urllib.parse.parse_qs(u.query).get("ticker", [""])[0]
                if re.fullmatch(r"KX(BTC|GOLD)15M-\w{11}-\d\d", t): return self.reply(json.dumps(market(t)).encode())
            self.send_error(404)
        except (BrokenPipeError, ConnectionResetError): pass
        except Exception as e:
            try: self.send_error(500, type(e).__name__)
            except OSError: pass
    def reply(self, body, kind="application/json"):
        small = len(body) > 2000 and "gzip" in (self.headers.get("Accept-Encoding") or ""); body = gzip.compress(body, 1) if small else body
        self.send_response(200); self.send_header("Content-Type", kind); [self.send_header("Content-Encoding", "gzip")] if small else None; self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass

class Guest(Handler):
    """For other devices: they can look and nothing else. Only answers devices on the same network, never the internet."""
    look_only = True
    def local(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        try: ipaddress.ip_address(host); known = True      # another website can rename itself to a name, but not to an address
        except ValueError: known = host.lower() == names()[1].lower()
        return known and not ipaddress.ip_address(self.client_address[0]).is_global and sharing()
    def do_POST(self): self.send_error(403)

class Server(http.server.ThreadingHTTPServer): daemon_threads = True

_guests = []
def link(): ip = names()[0]; return f"http://{ip}:{PORT}" if _guests and ip and sharing() else None

def let_others_look(port=PORT):
    """A second door for other devices. Changes to can_look in config.yaml count within seconds."""
    while not _guests:
        if sharing():
            try: s = Server(("0.0.0.0", port), Guest)
            except OSError as e: print(f"  Other devices can't open the page: {e}", flush=True); return
            _guests.append(s); print(f"  Other devices on this Wi-Fi can look at {link()}", flush=True); s.serve_forever()
        time.sleep(5)

def serve(port=PORT):
    s = Server(("127.0.0.1", port), Handler); threading.Thread(target=follow, daemon=True).start()
    for k in feeds.SOURCES: threading.Thread(target=track_source, args=(k,), daemon=True).start()
    threading.Thread(target=track_poly, daemon=True).start(); polymarket.start(); trend.start(lambda: _asked[0])
    threading.Thread(target=let_others_look, daemon=True).start(); ai.start(); return s

def start():
    """Called by the bot. If another page server is already running, that one keeps working, and this one takes over when it closes."""
    def wait():
        while True:
            time.sleep(5)
            try: s = serve()
            except OSError: continue
            print(f"See the bots at http://localhost:{PORT}", flush=True); return s.serve_forever()
    try: s = serve()
    except OSError: print(f"The bot page is already open at http://localhost:{PORT}", flush=True); threading.Thread(target=wait, daemon=True).start(); return
    threading.Thread(target=s.serve_forever, daemon=True).start(); print(f"See the bots at http://localhost:{PORT}", flush=True)

def run(show=True):
    if show: threading.Timer(.7, webbrowser.open, (f"http://localhost:{PORT}",)).start()
    try: s = serve()
    except OSError: time.sleep(1.5); print(f"Already running at http://localhost:{PORT}"); return
    print(f"The bots are at http://localhost:{PORT}. Stop with Ctrl+C.", flush=True); s.serve_forever()

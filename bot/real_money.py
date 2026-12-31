"""Real bets on the owner's own Kalshi account: a copy of each bet made by the one bot the owner chose. THIS FILE SPENDS REAL MONEY.

Nothing happens until the owner connects the account and switches it on, both on the bots' page. STOP and the switch stop new bets at once.
Everything about the account lives in ~/.kalshi-bots, outside the project, so no copy of the project or of its data ever holds the key:
    kalshi.key    the private key, made on this Mac or pasted by the owner, and never shown. Kalshi only gets the public half
    account.json  the key's id at Kalshi, and the one project folder that may bet. A test copy of the project can't
    switch.json   on or off. Missing means off
    amount.json   the size of a bet, the daily loss stop and the total loss limit, as percentages of the Kalshi portfolio, once the owner set them on the page. Missing means the dollars in config.yaml
    day.json      what the portfolio was worth when today began, so the daily stop stays the same all day, plus the deposits since. Also when the owner had today's loss count start over
    total.json    when the owner had the total loss limit start again. Missing means it counts from the first bet that has a `worth`
    follow.json   which bot it copies. Missing means the Solo bot
    move.json     whether money in other parts of the account is moved to the part crypto bets use. Missing means no
    bets.csv      every real bet, written down BEFORE it is sent
An order is sent once and never again. If the answer gets lost, watch() asks Kalshi what happened.
It sells in one case only: the Main bot sold its bet early, and this is the real copy of that bet. It sells at most what it bought itself, never the owner's own contracts, and it never buys back in.
It moves money in one case only: the owner switched that on, and the money goes from another part of their own Kalshi account to the part crypto bets use. Never out of the account, and never the other way."""
import base64, contextlib, csv, datetime as dt, fcntl, json, os, sys, threading, time, uuid
from decimal import Decimal, ROUND_DOWN, ROUND_FLOOR
from pathlib import Path
import requests
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa
from . import eager, feeds, ledger
from .strategy import FEE_RATE, ROOT, fee, load_config, stopped
DIR = Path.home()/".kalshi-bots"
SITE, API = "https://api.elections.kalshi.com", "/trade-api/v2"
COLS = ["id", "bot", "ticker", "entered", "rule", "side", "bot_cost", "limit", "asked", "status", "why", "order_id", "contracts", "cost", "fee", "confirmed", "result", "settled_at", "pnl", "worth",      # worth: the whole portfolio when the bet was sized, for the total loss limit
        "sell", "sell_why", "sell_id", "sell_order", "sell_limit", "bot_sold", "sold", "sold_price", "sold_fee", "sold_sure", "sold_at"]      # the early sale, if there was one. bot_sold is the price the bot saw, sold is how many contracts went
# sell: sending, filled (all or a part), nothing (nobody bought at our price), refused, skipped, lost. Whatever wasn't sold is held to the end
# status: sending (sent, or about to be, and the answer isn't known yet), filled, nothing (nobody sold at our price), refused, skipped, lost (never reached Kalshi)
DEFAULTS = dict(max_worse_cents=1, sell_early=True, sell_worse_cents=5, most_eager="Normal", most_eager_main=None, max_loss_total=None)
TOTAL = 50      # the total loss limit in percent, until the owner saves another
FRESH, GIVE_UP, STALE, DEAREST = 5, 120, 180, Decimal(".99")      # seconds a bet stays worth copying; seconds before a missing order counts as never placed; seconds a balance is good enough to size a bet; never offers more than this
BOTS, FIRST = ("solo", "main", "chance", "coinbase", "late98", "middle", "dip", "predict"), "solo"      # the ones it can follow. The limit test only guesses whether its offers would fill, so it isn't one
MOVE_MONEY = "https://kalshi.com/account/exchange-indexes"
def _fresh(): return dict(money=None, trouble="", at=0, part=None, others={}, seen={}, moved=None, move_trouble="", deposit_trouble="", move_wait=0, soon=False)
_s, _lock, _now = requests.Session(), threading.RLock(), _fresh()

# ---- settings, files and the switch
def settings(cfg):
    """The real_money part of config.yaml, with the percentages chosen on the page turned into dollars. Anything missing or odd means no bets, never a guess."""
    if not (DIR/"amount.json").exists(): return _checked(cfg)
    p, new = percents(), {}
    if p:
        m = _now["money"]
        if not m or time.time()-_now["at"] > STALE: raise ValueError("your Kalshi balance isn't known right now, so the percentages can't be turned into dollars")
        new = dict(dollars_per_bet=_cents(m[2]*p[0]/100), max_loss_per_day=_cents(day_start()*p[1]/100), total_percent=total_percent(), worth=m[2])
        if new["dollars_per_bet"] < .01: raise ValueError(f"{p[0]:g}% of your portfolio is less than a cent")
    else:      # an amount in dollars, saved before the page had percentages
        new = dict(dollars_per_bet=_load("amount.json").get("dollars"))
        if type(new["dollars_per_bet"]) not in (int, float): raise ValueError("the bet amount couldn't be read. Set it again on the page")
    if p and new["dollars_per_bet"] > new["max_loss_per_day"] and p[0] <= p[1]: raise ValueError("your portfolio grew so much today that one bet is bigger than today's loss stop. The stop is worked out again after midnight, or when you save new percentages")
    return _checked(dict(cfg, real_money=dict(cfg.get("real_money") or {}, **new)))

def _cents(x): return int(x*100+1e-6)/100      # rounds down

def percents():
    """(a bet, the daily loss stop) in percent, or None while they are still in dollars."""
    j = _load("amount.json"); p = j.get("bet_percent"), j.get("stop_percent")
    return p if all(type(v) in (int, float) and 0 < v <= 100 for v in p) else None

def total_percent():
    """How far real bets may fall below their best point, in percent."""
    v = _load("amount.json").get("total_percent", TOTAL)
    if type(v) not in (int, float) or not 0 < v <= 100: raise ValueError("the total loss limit couldn't be read. Set it again on the page")
    return v

def below_best(rows):
    """How far real bets are below their best point, in percent, counting open ones as lost. Each result counts as a share of the portfolio its bet was sized from, so deposits, withdrawals and the owner's own bets are neither a profit nor a loss."""
    since = _load("total.json").get("since"); now = best = 1; mine = [r for r in rows if r.get("worth") and r["status"] in ("filled", "sending") and (type(since) not in (int, float) or feeds.iso(r["entered"]) >= since)]
    for r in mine:
        if r["result"]: now = max(0, now*(1+float(r["pnl"])/float(r["worth"]))); best = max(best, now)
    for r in mine:
        if not r["result"]: now *= max(0, 1-at_stake(r)/float(r["worth"]))
    return max(0, 100*(1-now/best))

def total_again():
    """The owner lets real bets go on after the total loss limit: the best point is now. Every bet stays on record, and the daily stop still counts."""
    with _alone():
        if any(r["status"] == "sending" or r["status"] == "filled" and not r["result"] for r in bets()): raise ValueError("A real bet is still open. Try again once it's finished")
        _save("total.json", json.dumps(dict(since=int(time.time()))))

def _today(rows):
    today = dt.datetime.now().astimezone().date(); return [r for r in rows if ledger.day(r) == today]

def _reset():
    """When the owner had today's loss count start over, or None."""
    d = _load("day.json"); return d.get("since") if d.get("day") == dt.datetime.now().astimezone().date().isoformat() and type(d.get("since")) in (int, float) else None

def _counted(rows):
    """Today's bets that count towards the daily stop: all of them, or only the ones since it was started over."""
    since = _reset(); return [r for r in _today(rows) if since is None or feeds.iso(r["entered"]) >= since]

def _so_far(): return round(sum(float(r["pnl"]) for r in _counted(bets()) if r["result"]), 2)

def _before_today():
    """The portfolio without the finished real bets that count today: what it was worth when the day's count began, apart from the owner's own bets and deposits since."""
    return round(_now["money"][2]-_so_far(), 2)

def day_start(again=False):
    """Worked out once a day and then kept, so neither open bets nor results move the stop. Deposits since are added (see add_deposits). Saving new percentages works it out again, which never forgets today's losses."""
    with _lock:
        today, d = dt.datetime.now().astimezone().date().isoformat(), _load("day.json")
        if again or d.get("day") != today or type(d.get("worth")) not in (int, float): d = dict(day=today, worth=_before_today(), since=_reset(), at=time.time()); _save("day.json", json.dumps(d))
        return round(d["worth"]+_added(d), 2)

def _added(d): return d["added"] if type(d.get("added")) in (int, float) and d["added"] > 0 else 0

def _deposits(since):
    """Dollars that arrived in the account after this moment, by Kalshi's own list of deposits. Its fees come off."""
    total, cursor = 0, ""
    for _ in range(20):
        j = _ask("/portfolio/deposits", limit=500, **(dict(cursor=cursor) if cursor else {})); cursor = j.get("cursor") or ""
        for x in j.get("deposits") or []:
            at = x.get("finalized_ts") or 0; at = at/1000 if at > 1e11 else at      # seconds, or milliseconds
            if x["status"] == "applied" and at > since: total += x["amount_cents"]-(x.get("fee_cents") or 0)
        if not cursor: return max(0, total)/100
    raise Refused("Kalshi's list of deposits is too long to read")

def add_deposits():
    """Money added during the day counts towards the daily stop too. Only real deposits do, so winning never raises the stop, and never by more than the portfolio has grown, so nothing counts twice."""
    d = _load("day.json"); at = d.get("at") or (DIR/"day.json").stat().st_mtime      # the file's own time, if it's from before this was written down
    total = _deposits(at)
    with _lock:
        d = _load("day.json"); old = _added(d); new = round(min(total, max(old, _before_today()-d["worth"], 0)), 2)
        if d.get("at", at) != at or abs(new-old) < .005: return      # the day started again in the meantime, or nothing new
        _save("day.json", json.dumps(dict(d, at=at, added=new))); print(f"  REAL BETS: ${new:.2f} added to the account today now counts towards the daily stop", flush=True)

def start_over():
    """The owner asked for a fresh daily stop: today's losses so far no longer count towards it, and the percentage is taken from the portfolio as it is now. Lasts until midnight. Every bet stays on record, and max_loss_total still counts them all."""
    if not percents(): raise ValueError("Set the percentages first")
    with _alone():
        if any(r["status"] == "sending" or r["status"] == "filled" and not r["result"] for r in bets()): raise ValueError("A real bet is still open. Try again once it's finished")
        try: refresh()
        except Exception as e: raise ValueError(f"Nothing was changed: {e if isinstance(e, Refused) else 'Kalshi is not answering'}")
        _save("day.json", json.dumps(dict(day=dt.datetime.now().astimezone().date().isoformat(), worth=round(_now["money"][2], 2), since=time.time(), at=time.time())))

def _checked(cfg):
    o = {**DEFAULTS, **(cfg.get("real_money") or {})}; number = lambda v: type(v) in (int, float) and 0 < v < float("inf")
    if not number(o.get("dollars_per_bet")) or not number(o.get("max_loss_per_day")): raise ValueError("real_money in config.yaml needs dollars_per_bet and max_loss_per_day, both above 0")
    if o["max_loss_total"] is not None and not number(o["max_loss_total"]): raise ValueError("max_loss_total has to be above 0")
    if o["dollars_per_bet"] > o["max_loss_per_day"]: raise ValueError("one real bet can't be bigger than the daily loss stop")
    if type(o["max_worse_cents"]) not in (int, float) or not 0 <= o["max_worse_cents"] <= 5: raise ValueError("max_worse_cents has to be 0 to 5")
    if type(o["sell_worse_cents"]) not in (int, float) or not 0 <= o["sell_worse_cents"] <= 20: raise ValueError("sell_worse_cents has to be 0 to 20")
    if type(o["sell_early"]) is not bool: raise ValueError("sell_early has to be true or false")
    o["most_eager_main"] = o["most_eager_main"] or o["most_eager"]      # the Main bot can have its own limit
    if o["most_eager"] not in eager.NAMES or o["most_eager_main"] not in eager.NAMES: raise ValueError("most_eager and most_eager_main have to be one of the slider's names")
    return o

def _load(name):
    try: x = json.loads((DIR/name).read_text())
    except (OSError, ValueError): return {}
    return x if isinstance(x, dict) else {}

def _save(name, text):
    """Only this Mac's user can read these files."""
    DIR.mkdir(mode=0o700, exist_ok=True); tmp = DIR/(name+".tmp")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f: f.write(text); f.flush(); os.fsync(f.fileno())
    tmp.replace(DIR/name)

def connected():
    a = _load("account.json"); return sys.platform == "darwin" and bool(a.get("key_id")) and a.get("folder") == str(ROOT.resolve()) and (DIR/"kalshi.key").exists()

def is_on(): return connected() and _load("switch.json").get("on") is True

def following(): b = _load("follow.json").get("bot"); return b if b in BOTS else FIRST

@contextlib.contextmanager
def _alone():
    """One change to bets.csv at a time, also between two running copies."""
    DIR.mkdir(mode=0o700, exist_ok=True)
    with _lock, open(DIR/"lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield

def bets(): return ledger.read(DIR/"bets.csv")

def _write(rows):
    import io
    out = io.StringIO(); w = csv.DictWriter(out, COLS); w.writeheader(); w.writerows(rows); _save("bets.csv", out.getvalue())

def _change(id, **new):
    with _alone():
        rows = bets()
        for r in rows:
            if r["id"] == id: r.update(new)
        _write(rows)

# ---- talking to Kalshi
class Refused(Exception):
    """Kalshi said no, so nothing was bought."""
class Unknown(Exception):
    """No clear answer. The order may or may not have gone through."""

def _headers(method, path):
    """Kalshi's sign-in: the time, the method and the path, signed with the private key."""
    key = serialization.load_pem_private_key((DIR/"kalshi.key").read_bytes(), None); at = str(int(time.time()*1000)); text = (at+method+path).encode()
    sig = key.sign(text) if isinstance(key, ed25519.Ed25519PrivateKey) else key.sign(text, padding.PSS(padding.MGF1(hashes.SHA256()), padding.PSS.DIGEST_LENGTH), hashes.SHA256())
    return {"KALSHI-ACCESS-KEY": _load("account.json").get("key_id", ""), "KALSHI-ACCESS-TIMESTAMP": at, "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode()}

def _reason(r):
    try: j = r.json(); e = j.get("error") if isinstance(j.get("error"), dict) else j; return str(e.get("code") or ""), str(e.get("details") or e.get("message") or "")
    except (ValueError, AttributeError): return "", ""

def _ask(path, **q):
    r = _s.get(SITE+API+path, params=q, headers=_headers("GET", API+path), timeout=5, allow_redirects=False)
    if r.status_code != 200: raise Refused(plain(r.status_code, *_reason(r)))
    return r.json()

def _send(order):
    """The only place that sends an order. Called once per bet and once per early sale, and it never tries again."""
    path = API+"/portfolio/events/orders"
    try: r = _s.post(SITE+path, json=order, headers=_headers("POST", path), timeout=10, allow_redirects=False)
    except requests.RequestException as e: raise Unknown(type(e).__name__)
    code, details = _reason(r) if r.status_code != 201 else ("", "")
    if r.status_code == 201:
        try: j = r.json(); return str(j["order_id"]), float(j["fill_count"])
        except (ValueError, KeyError, TypeError): raise Unknown("an answer that couldn't be read")
    if 400 <= r.status_code < 500 and r.status_code != 408 and code not in ("order_in_progress", "order_already_exists"): raise Refused(plain(r.status_code, code, details))
    raise Unknown(f"{r.status_code} {code}".strip())

def _transfer(source, part, cents):
    """The only place that moves money, always inside the owner's own account. Tried once: the next round looks at the balance again instead of repeating it."""
    path = API+"/portfolio/intra_exchange_instance_transfer"      # the amount is in hundredths of a cent
    try: r = _s.post(SITE+path, json=dict(client_transfer_id=str(uuid.uuid4()), source="event_contract", destination="event_contract", source_exchange_shard=source, destination_exchange_shard=part, amount=cents*100), headers=_headers("POST", path), timeout=10, allow_redirects=False)
    except requests.RequestException as e: raise Unknown(type(e).__name__)
    if r.status_code == 200: return
    if 400 <= r.status_code < 500 and r.status_code != 408: raise Refused(plain(r.status_code, *_reason(r)))
    raise Unknown(str(r.status_code))

def plain(status, code, details):
    """Kalshi's error codes in plain words. The list is on docs.kalshi.com/getting_started/order_errors."""
    if code in ("insufficient_balance", "insufficient_shard_balance"): return f"not enough money in the part of your Kalshi account used for crypto. Move some there at {MOVE_MONEY}"
    if code == "header_timestamp_expired": return "this Mac's clock is wrong"
    if status == 401: return "Kalshi doesn't accept the key. Check the Key ID"+(f" ({details})" if details else "")
    if code.startswith("insufficient_scope") or code == "permission_denied": return "the key isn't allowed to do this. It needs permission to read and to trade"
    if code in ("market_inactive", "trading_is_paused", "exchange_is_paused"): return "Kalshi isn't taking bets in this market right now"
    return " ".join(x for x in (f"Kalshi said no ({status})", code.replace("_", " "), details) if x)[:200]

# ---- one bet
def best_offer(cost, rule, cfg, o, bot="main"):
    """The most it will pay per contract, on Kalshi's price steps: 0.1 cent below 10 and above 90 cents, 1 cent between. Never a price where the bot's own rule would say no."""
    from . import side, solo
    most = solo.RULE["most"] if bot == "solo" else side.TESTS[bot][4] if bot == "late98" else 1 if rule != "main" else 1/(cfg if bot in ("main", "dip") else side.TESTS[bot][3])["main_rule"]["min_multiplier"]
    cap = min(DEAREST, Decimal(str(round(most, 6))))
    p = min(Decimal(str(cost))+Decimal(str(o["max_worse_cents"]))/100, cap); step = Decimal(".01") if Decimal(".1") <= p <= Decimal(".9") else Decimal(".001")
    return p.quantize(step, ROUND_FLOOR)

def order(id, ticker, side, limit, dollars):
    """Kalshi quotes everything as the price of Yes, so buying No at 80 cents is an offer to sell Yes at 20. Whatever doesn't fill at once is cancelled."""
    n = (Decimal(str(dollars))/limit).quantize(Decimal(".01"), ROUND_DOWN)
    return dict(ticker=ticker, client_order_id=id, side="bid" if side == "up" else "ask", count=f"{n:.2f}", price=f"{limit if side == 'up' else 1-limit:.4f}", time_in_force="immediate_or_cancel", self_trade_prevention_type="taker_at_cross")

def at_stake(r):
    """The most a bet without a result can still lose. If the answer isn't known yet, that's all of it. What an early sale brought in comes off, at its lowest possible price until Kalshi confirms it. Below zero is a profit that's already certain."""
    n, p = (float(r["contracts"]), float(r["cost"])) if r["status"] == "filled" else (float(r["asked"]), float(r["limit"]))
    return n*p+(float(r["fee"]) if r["confirmed"] else n*fee(p))-came_in(r)

def came_in(r):
    """Dollars from the early sale, after its fee."""
    if r.get("sell") != "filled": return 0.0
    n = float(r["sold"]); p = float(r["sold_price"] if r["sold_sure"] else r["sell_limit"]); return n*p-(float(r["sold_fee"]) if r["sold_sure"] else n*fee(p))

def kept(r):
    """Contracts it still holds."""
    return round(float(r["contracts"])-(float(r["sold"]) if r.get("sell") == "filled" else 0), 2)

def lost(rows):
    """Money lost in these bets, counting open ones as lost. Below zero is a profit."""
    return sum(-float(r["pnl"]) if r["result"] else at_stake(r) for r in rows if r["status"] in ("filled", "sending"))

def past_total(rows, o, next_bet):
    """Whether losing one more bet would go past the total loss limit."""
    return bool(o.get("total_percent")) and 100-(100-below_best(rows))*max(0, 1-next_bet/o["worth"]) > o["total_percent"]+1e-9

def over_limit(rows, o, next_bet):
    if past_total(rows, o, next_bet): return f"another bet could take real bets past your total loss limit, {o['total_percent']:g}% below their best point. They are {below_best(rows):.1f}% below it now"
    day = lost(_counted(rows))
    if day+next_bet > o["max_loss_per_day"]+1e-9: return f"another bet could take today's loss past ${o['max_loss_per_day']:g}"
    if o["max_loss_total"] and lost(rows)+next_bet > o["max_loss_total"]+1e-9: return f"another bet could take the total loss past ${o['max_loss_total']:g}"

def own_position(ticker):
    """Contracts already held in this market: above zero for Up, below for Down."""
    return sum(float(p["position_fp"]) for p in _ask("/portfolio/positions", ticker=ticker).get("market_positions") or [] if p["ticker"] == ticker)

def copy(bot, t):
    """Copies one bet. Returns the row it wrote, or None if this market already has one."""
    cfg = load_config(); o = settings(cfg); limit = best_offer(t["cost"], t.get("rule") or bot, cfg, o, bot); body = order(str(uuid.uuid4()), t["ticker"], t["side"], limit, o["dollars_per_bet"]); n = float(body["count"])
    row = dict.fromkeys(COLS, "") | dict(id=body["client_order_id"], bot=bot, ticker=t["ticker"], entered=t["entered"], rule=t.get("rule") or bot, side=t["side"], bot_cost=t["cost"], limit=str(limit), asked=body["count"], status="sending", worth=o.get("worth", ""))
    late = lambda: time.time()-feeds.iso(t["entered"]) > FRESH; why = None
    most = o["most_eager_main"] if bot == "main" else o["most_eager"]
    if eager.NAMES.index(eager.at(t)) > eager.NAMES.index(most): why = f"the bot's slider was at {eager.at(t)}, and real bets stop at {most}"
    if not why:
        try: held = own_position(t["ticker"])
        except (Refused, requests.RequestException, ValueError, KeyError) as e: why = f"couldn't check your own bets first: {e if isinstance(e, Refused) else type(e).__name__}"
        else:
            if held and (held > 0) != (t["side"] == "up"): why = "you already hold the other side of this market"
    with _alone():
        rows = bets()
        if any(r["ticker"] == t["ticker"] for r in rows): return None
        why = why or (None if n else "the amount is too small to buy anything") or over_limit(rows, o, n*float(limit)+n*fee(float(limit))) or ("the STOP file is on" if stopped() else "it was switched off" if not is_on() else "you chose another bot" if following() != bot else "it took too long to get ready" if late() else None)
        if why: row.update(status="skipped", why=why)
        _write(rows+[row])
    if not why:
        try: id, got = _send(body); new = dict(status="filled" if got else "nothing", order_id=id, contracts=got, cost=str(limit), why="" if got else "nobody was selling at that price any more")
        except Refused as e: new = dict(status="refused", why=str(e))
        except Unknown as e: new = dict(why=f"no clear answer from Kalshi yet ({e})")
        _change(row["id"], **new); row.update(new)
    print(f"  REAL BET {row['side']} {row['ticker']}: {row['status']}{', '+row['why'] if row['why'] else ''}", flush=True); return row

def follow(bot, t):
    """Every bot calls this right after its own bet is saved. It returns at once, and trouble here can't disturb the bot."""
    try:
        if bot != following() or not is_on(): return
    except Exception as e: print(f"  real bets: {type(e).__name__}: {e}", flush=True); return
    def go(t=dict(t)):
        try: copy(bot, t)
        except Exception as e: _now["trouble"] = f"A bet wasn't copied: {e}"; print(f"  real bets: {type(e).__name__}: {e}", flush=True)
    threading.Thread(target=go).start()

# ---- the early sale
def sale_order(id, ticker, side, limit, n):
    """Selling Up is an offer to sell Yes. Selling Down is an offer to buy Yes at a dollar minus our price. reduce_only makes Kalshi itself refuse to go past what the account holds."""
    return dict(ticker=ticker, client_order_id=id, side="ask" if side == "up" else "bid", count=f"{n:.2f}", price=f"{limit if side == 'up' else 1-limit:.4f}", time_in_force="immediate_or_cancel", self_trade_prevention_type="taker_at_cross", reduce_only=True)

def lowest(price, o):
    """The least it will take per contract, on Kalshi's price steps."""
    p = max(Decimal(str(price))-Decimal(str(o["sell_worse_cents"]))/100, Decimal(".01")); step = Decimal(".01") if Decimal(".1") <= p <= Decimal(".9") else Decimal(".001")
    return p.quantize(step, ROUND_FLOOR)

def sell_copy(bot, ticker, price, at):
    """Sells the real copy of one bet, once. Returns its row, or None if there is nothing of ours to sell. Whatever isn't sold is held to the end."""
    ours = lambda r: r["ticker"] == ticker and r["bot"] == bot and r["status"] in ("filled", "sending") and not r["result"] and not r["sell"]
    r = next((r for r in bets() if ours({**dict.fromkeys(COLS, ""), **r})), None)
    if not r: return None
    o = _checked(dict(load_config(), real_money={**dict(dollars_per_bet=1, max_loss_per_day=1), **{k: v for k, v in (load_config().get("real_money") or {}).items() if k in ("sell_early", "sell_worse_cents")}}))      # the bet size and the loss limits don't matter for a sale, so an unknown balance can't block one
    if not o["sell_early"]: return None
    limit = lowest(price, o); why = held = None
    if r["status"] == "sending": why = "it wasn't known yet whether the bet itself went through"
    else:
        try: held = own_position(ticker)*(1 if r["side"] == "up" else -1)
        except (Refused, requests.RequestException, ValueError, KeyError) as e: why = f"couldn't check what your account holds first: {e if isinstance(e, Refused) else type(e).__name__}"
        else:
            if held < float(r["contracts"])-.005: why = "your account holds fewer contracts than this bet bought, so you seem to have sold some yourself"
    with _alone():
        rows = bets(); r = next((x for x in rows if x["id"] == r["id"] and ours({**dict.fromkeys(COLS, ""), **x})), None)
        if not r: return None
        n = float(r["contracts"] or 0); body = sale_order(str(uuid.uuid4()), ticker, r["side"], limit, n)
        why = why or ("the STOP file is on" if stopped() else "real bets were switched off" if not is_on() else "it took too long to get ready" if time.time()-at > 2*FRESH else None)
        r.update(sell="skipped" if why else "sending", sell_why=why or "", sell_id="" if why else body["client_order_id"], sell_limit=str(limit), bot_sold=price, sold_at=dt.datetime.now().astimezone().isoformat(timespec="seconds")); _write(rows)
    if not why:
        try: id, got = _send(body); new = _sold(r, id, got)
        except Refused as e: new = dict(sell="refused", sell_why=str(e))
        except Unknown as e: new = dict(sell_why=f"no clear answer from Kalshi yet ({e})")
        _change(r["id"], **new); r.update(new)
    print(f"  REAL SALE {r['side']} {ticker}: {r['sell']} {r['sold']}{', '+r['sell_why'] if r['sell_why'] else ''}", flush=True); return r

def _sold(r, order_id, got):
    return dict(sell="filled" if got else "nothing", sell_order=order_id, sold=got or "", sell_why="" if got >= float(r["contracts"])-.005 else "only a part was sold" if got else "nobody was buying near that price any more")

def sell(bot, t, price):
    """The Main bot calls this right after it sold its own bet early. Like follow(), it returns at once and can't disturb the bot."""
    def go(ticker=t["ticker"], at=time.time()):
        try: sell_copy(bot, ticker, price, at)
        except Exception as e: _now["trouble"] = f"A bet wasn't sold early: {e}"; print(f"  real bets: {type(e).__name__}: {e}", flush=True)
    try:
        if connected(): threading.Thread(target=go).start()
    except Exception as e: print(f"  real bets: {type(e).__name__}: {e}", flush=True)

def _fills(order_id, ticker_side):
    """(contracts, average price of our side, fee) that Kalshi has on record for one order."""
    f = [x for x in _ask("/portfolio/fills", order_id=order_id, limit=1000)["fills"] if x["order_id"] == order_id]; n = sum(float(x["count_fp"]) for x in f); price = "yes_price_dollars" if ticker_side == "up" else "no_price_dollars"
    return round(n, 2), round(sum(float(x["count_fp"])*float(x[price]) for x in f)/n, 6) if n else None, round(sum(float(x["fee_cost"]) for x in f), 6)

# ---- afterwards: what really happened
def sort_out(r):
    """Moves one unfinished bet along: finds an order whose answer got lost, then its real price and fee, then its result."""
    if r["status"] == "sending":
        age = time.time()-feeds.iso(r["entered"])
        if age < 15: return      # Kalshi's list runs a moment behind, and the answer may still come
        o = next((x for x in _ask("/portfolio/orders", ticker=r["ticker"], limit=1000)["orders"] if x["client_order_id"] == r["id"]), None)
        if o: got = float(o["fill_count_fp"]); _change(r["id"], status="filled" if got else "nothing", order_id=o["order_id"], contracts=got, cost=r["limit"], why="" if got else "nobody was selling at that price any more")
        elif age > GIVE_UP: _change(r["id"], status="lost", why="it never reached Kalshi")
    elif not r["confirmed"]:
        n, cost, paid = _fills(r["order_id"], r["side"])
        if n and n > float(r["contracts"])-.005: _change(r["id"], contracts=n, cost=cost, fee=paid, confirmed="yes")
    elif r.get("sell") == "sending":      # the sale's answer got lost. Until it's found, the whole bet counts as at risk
        age = time.time()-feeds.iso(r["sold_at"])
        if age < 15: return
        o = next((x for x in _ask("/portfolio/orders", ticker=r["ticker"], limit=1000)["orders"] if x["client_order_id"] == r["sell_id"]), None)
        if o: _change(r["id"], **_sold(r, o["order_id"], float(o["fill_count_fp"])))
        elif age > GIVE_UP: _change(r["id"], sell="lost", sell_why="the sale never reached Kalshi")
    elif r.get("sell") == "filled" and not r["sold_sure"]:
        n, price, paid = _fills(r["sell_order"], r["side"])
        if n and n > float(r["sold"])-.005: _change(r["id"], sold=n, sold_price=price, sold_fee=paid, sold_sure="yes")
    elif r.get("sell") == "filled" and kept(r) < .005: pnl = round(-at_stake(r), 2); _change(r["id"], result="sold", pnl=pnl, settled_at=""); print(f"  REAL BET {r['ticker']} sold early ${pnl:+.2f}", flush=True)
    else:
        res, val = feeds.result(r["ticker"])
        if res in ("yes", "no"): left = kept(r); stake = at_stake(r); ledger.settle(r, res); r["pnl"] = round((left if r["result"] == "won" else 0)-stake, 2); _change(r["id"], result=r["result"], pnl=r["pnl"], settled_at=val); print(f"  REAL BET {r['ticker']} {r['result']} ${r['pnl']:+.2f}", flush=True)

def money():
    """(all the money ready to bet, the part of it that crypto bets can use, the whole portfolio: that money plus what open bets are worth now). Kalshi keeps those apart. Its own app and website move money across for an order, but an order through a key can't."""
    known = feeds._get(f"{feeds.KALSHI}/series/KXBTC15M")["series"].get("exchange_index"); part = known or 0; j = _ask("/portfolio/balance")
    _now.update(part=known if type(known) is int else None, others={b["exchange_index"]: int(Decimal(str(b["balance"]))*100) for b in j.get("balance_breakdown") or [] if b["exchange_index"] != part})      # whole cents
    cash = float(j["balance_dollars"]); return cash, sum(float(b["balance"]) for b in j.get("balance_breakdown") or [] if b["exchange_index"] == part), cash+float(j["portfolio_value_dollars"])

def refresh():
    _now.update(money=money(), trouble="", at=time.time())
    if not percents(): return
    day_start()
    try: add_deposits(); _now["deposit_trouble"] = ""
    except Exception as e:      # the stop stays where it was, so this can only make it stricter
        why = str(e) if isinstance(e, Refused) else "no clear answer from Kalshi"
        if why != _now["deposit_trouble"]: print(f"  real bets: couldn't look for deposits: {why} ({type(e).__name__})", flush=True)
        _now["deposit_trouble"] = why

def moves(): return _load("move.json").get("on") is True

def top_up(now=False):
    """Moves whatever is in other parts of the account to the part crypto bets use. By itself it only takes money that was already there a minute ago, so it can't grab what Kalshi's app just moved for one of the owner's own orders."""
    before, _now["seen"] = _now["seen"], dict(_now["others"])
    if not (moves() and connected()) or stopped() or _now["part"] is None or not now and time.time() < _now["move_wait"]: return
    _now["move_trouble"] = ""
    for source, cents in _now["others"].items():
        n = cents if now else min(cents, before.get(source, 0))
        if n < 1: continue
        try: _transfer(source, _now["part"], n)
        except (Refused, Unknown) as e: _now.update(move_trouble=str(e) if isinstance(e, Refused) else "no clear answer from Kalshi", move_wait=time.time()+600, seen={}); print(f"  REAL MONEY: couldn't move ${n/100:.2f} to the crypto part: {_now['move_trouble']}", flush=True); return
        _now.update(moved=(n/100, time.time()), soon=True, seen={}); print(f"  REAL MONEY: moved ${n/100:.2f} to the crypto part of the Kalshi account", flush=True)

def keep_ready(on):
    """The page's button. Switching it on moves the money right away."""
    if on is not True: return _save("move.json", json.dumps(dict(on=False)))
    if not connected(): raise ValueError("Connect your Kalshi account first")
    try: refresh()
    except Exception as e: raise ValueError(f"Nothing was changed: {e if isinstance(e, Refused) else 'Kalshi is not answering'}")
    _save("move.json", json.dumps(dict(on=True))); top_up(now=True)

def look():
    """One round of checking. Each part fails on its own."""
    if not connected(): return
    for r in bets():
        if r["status"] == "sending" or r["status"] == "filled" and not r["result"]:
            try: sort_out(r)
            except Exception as e: print(f"  real bets: couldn't check {r['ticker']}: {type(e).__name__}: {e}", flush=True)
    if time.time()-_now["at"] > 60 or _now["soon"]:
        _now["soon"] = False
        try: refresh(); top_up()
        except Exception as e: _now.update(money=None, trouble=f"Kalshi: {e}" if isinstance(e, Refused) else "Kalshi isn't answering")
        _now["at"] = time.time()

def watch():
    while True:
        try: look()
        except Exception as e: print(f"  real bets: {type(e).__name__}: {e}", flush=True)
        time.sleep(10)

def start(): threading.Thread(target=watch, daemon=True).start()

# ---- the page's buttons
def make_key():
    """A new private key stays in its file here. Only the public half is ever shown. An existing key is kept."""
    if sys.platform != "darwin": raise ValueError("Real bets only run on the Mac")
    with _alone():
        if not (DIR/"kalshi.key").exists(): _save("kalshi.key", ed25519.Ed25519PrivateKey.generate().private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())

def public():
    try: return serialization.load_pem_private_key((DIR/"kalshi.key").read_bytes(), None).public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    except (OSError, ValueError): return ""

def _private(text):
    """A private key the owner already has, as Kalshi hands it out. -> the same key, written the usual way."""
    try: k = serialization.load_pem_private_key(str(text).strip().encode(), None)
    except (ValueError, TypeError, UnsupportedAlgorithm): k = None
    if not isinstance(k, (ed25519.Ed25519PrivateKey, rsa.RSAPrivateKey)): raise ValueError("That doesn't look like a private key. Paste the whole file Kalshi gave you, with its BEGIN and END lines")
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()

def connect(key_id, private=None):
    """Saves the Key ID, and a private key if one was pasted, only if Kalshi accepts them. Reads the balance, places nothing, and leaves the switch off."""
    try: key_id = str(uuid.UUID(str(key_id).strip()))
    except ValueError: raise ValueError("That doesn't look like a Key ID. It's a long code with dashes, like 1a2b3c4d-…")
    text = _private(private) if str(private or "").strip() else None; old = _load("account.json"); file = DIR/"kalshi.key"; was = file.read_text() if file.exists() else None
    if text and connected(): raise ValueError("Disconnect the account that's connected now first")
    if text and old.get("key_id") and old.get("folder") != str(ROOT.resolve()) and Path(old.get("folder") or "/nowhere").exists(): raise ValueError(f"Another copy of the bots on this Mac is connected, in {old['folder']}. Disconnect it on its own page first")
    if not text and not public(): raise ValueError("Make the key first")
    if text: _save("kalshi.key", text)
    _save("switch.json", json.dumps(dict(on=False))); _save("account.json", json.dumps(dict(key_id=key_id, folder=str(ROOT.resolve()))))
    try: refresh()
    except Exception as e:
        _save("account.json", json.dumps(old))
        if text: _save("kalshi.key", was) if was else file.unlink()
        raise ValueError(f"Couldn't connect: {e if isinstance(e, Refused) else 'Kalshi is not answering'}")

def disconnect():
    """Forgets this account so another one can be connected. The key is deleted here. The list of bets, the limits and the settings belong to the old account, so they move to a folder of their own."""
    if not connected(): raise ValueError("No account is connected")
    with _alone():
        if any(r["status"] == "sending" or r["status"] == "filled" and not r["result"] for r in bets()): raise ValueError("A real bet is still open. Try again when its market has closed")
        _save("switch.json", json.dumps(dict(on=False))); (DIR/"kalshi.key").unlink(); old = DIR/f"before-{dt.datetime.now():%Y-%m-%d-%H%M%S}"; old.mkdir(mode=0o700)
        for n in ("account.json", "switch.json", "amount.json", "day.json", "total.json", "follow.json", "move.json", "bets.csv"):
            if (DIR/n).exists(): (DIR/n).rename(old/n)
        _now.update(_fresh())

def switch(on):
    if on is not True: return _save("switch.json", json.dumps(dict(on=False)))
    if not connected(): raise ValueError("Connect your Kalshi account first")
    try: refresh()
    except Exception as e: raise ValueError(f"Couldn't switch on: {e if isinstance(e, Refused) else 'Kalshi is not answering'}")
    o = settings(load_config())
    if _now["money"][1] < o["dollars_per_bet"]: raise ValueError(f"The crypto part of your Kalshi account has ${_now['money'][1]:.2f}. Move at least ${o['dollars_per_bet']:g} there first, at {MOVE_MONEY}")
    _save("switch.json", json.dumps(dict(on=True, since=time.time())))

def set_percents(bet, stop, total=None):
    """All together, so there is never a moment with a new bet size and an old stop."""
    good = lambda v: type(v) in (int, float) and .1 <= v <= 100 and abs(v*10-round(v*10)) < 1e-6
    if total is None: total = total_percent()
    if not good(bet) or not good(stop) or not good(total): raise ValueError("They all have to be percentages from 0.1 to 100, with at most one decimal")
    most = int(min(stop, total)/(1+FEE_RATE)*10)/10      # a bet has to fit under both limits together with the highest fee
    if bet > most: raise ValueError(f"With a {min(stop, total):g}% loss stop, the most a bet can be is {most:g}%. A bigger one could never be placed")
    if not connected(): raise ValueError("Connect your Kalshi account first")
    try: refresh()
    except Exception as e: raise ValueError(f"Nothing was changed: {e if isinstance(e, Refused) else 'Kalshi is not answering'}")
    day_start(again=True); _save("amount.json", json.dumps(dict(bet_percent=bet, stop_percent=stop, total_percent=total)))

def check():
    """Asks Kalshi for the balance right now. Places nothing."""
    if not connected(): raise ValueError("No account is connected yet")
    try: refresh()
    except Exception as e: _now.update(money=None, trouble=f"Kalshi: {e}" if isinstance(e, Refused) else "Kalshi isn't answering", at=time.time())

def press(j):
    """A button on the page. -> what the page shows next, with an error in plain words if it didn't work."""
    try:
        do = j.get("do")
        if do == "key": make_key()
        elif do == "connect": connect(j.get("key_id"), j.get("private"))
        elif do == "disconnect": disconnect(); print("  REAL BETS: the Kalshi account is disconnected", flush=True)
        elif do == "check": check()
        elif do == "percent": set_percents(j.get("bet"), j.get("stop"), j.get("total")); print(f"  REAL BETS are now {j['bet']:g}% of the portfolio each, with a daily loss stop at {j['stop']:g}% and a total loss limit at {total_percent():g}%", flush=True)
        elif do == "total_again": total_again(); print("  REAL BETS: the total loss limit starts again", flush=True)
        elif do == "start_over": start_over(); print("  REAL BETS: today's loss count starts over", flush=True)      # the page asks first
        elif do == "follow":
            if j.get("bot") not in BOTS: raise ValueError("It can't follow that bot")
            _save("follow.json", json.dumps(dict(bot=j["bot"]))); print(f"  REAL BETS now follow {j['bot']}", flush=True)
        elif do in ("move_on", "move_off"): keep_ready(do == "move_on"); print(f"  REAL MONEY: keeping the whole balance ready for crypto bets is {do[5:]}", flush=True)
        elif do in ("on", "off"): switch(do == "on"); print(f"  REAL BETS switched {do}", flush=True)
        else: raise ValueError("no such button")
    except (ValueError, OSError) as e: return dict(state(), error=str(e))
    return state()

def state():
    """What the page shows. The private key is never part of it."""
    out = dict(possible=sys.platform == "darwin", connected=connected(), on=is_on(), follows=following(), choices=BOTS, public=public(), money=_now["money"], checked=_now["at"], trouble=_now["trouble"], where=MOVE_MONEY, percent=percents(), reset=_reset(), counted=_so_far(), from_now=_before_today() if _now["money"] else None,
               moves=moves(), others=sum(_now["others"].values())/100, moved=_now["moved"], move_trouble=_now["move_trouble"], deposit_trouble=_now["deposit_trouble"], added=_added(_load("day.json")))
    try: o = settings(load_config()); out.update(stake=o["dollars_per_bet"], stop=o["max_loss_per_day"], total=o["max_loss_total"], total_percent=o.get("total_percent"), worse=o["max_worse_cents"], sells=o["sell_early"], most=o["most_eager"])
    except Exception as e: out["trouble"] = f"Real bets are blocked: {e}"; o = None
    rows = bets(); done = [r for r in rows if r["result"]]; sure = [r for r in rows if r["confirmed"]]; f = lambda v: float(v) if v not in ("", None) else None
    out["below"] = round(below_best(rows), 2); out["total_hit"] = bool(o) and past_total(rows, o, o["dollars_per_bet"]*1.04)
    if o and out["on"]: out["held"] = over_limit(rows, o, o["dollars_per_bet"]*1.04) or ""
    return dict(out, today=round(sum(float(r["pnl"]) for r in _today(done)), 2), profit=round(sum(float(r["pnl"]) for r in done), 2), finished=len(done), won=sum(r["result"] == "won" for r in done), sold=sum(r["result"] == "sold" for r in done),
                worse_by=round(100*sum(float(r["cost"])-float(r["bot_cost"]) for r in sure)/len(sure), 2) if sure else None, bets=[dict(bot=r["bot"], ticker=r["ticker"], at=feeds.iso(r["entered"]), side=r["side"], status=r["status"], why=r["why"], offered=f(r["bot_cost"]), cost=f(r["cost"]), contracts=f(r["contracts"]), fee=f(r["fee"]), confirmed=bool(r["confirmed"]), result=r["result"], pnl=f(r["pnl"]), sell=r.get("sell") or "", sell_why=r.get("sell_why") or "", sold=f(r.get("sold")), sold_price=f(r.get("sold_price")), bot_sold=f(r.get("bot_sold"))) for r in rows[::-1][:20]])

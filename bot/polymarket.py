"""The owner's own Polymarket US key, connected on the page's Real tab. It only reads the balance: NOTHING HERE CAN PLACE A BET, and there is no code for it.

Polymarket makes both halves of the key and shows the secret once, so it has to be pasted. It lives in ~/.kalshi-bots/polymarket.json, next to the Kalshi key: readable by this Mac's user only, outside the project, and never sent back to the page.
Every request is signed with it. How that works: docs.polymarket.us/api-reference/authentication"""
import base64, binascii, json, re, threading, time
import requests
from cryptography.hazmat.primitives.asymmetric import ed25519
from . import real_money
SITE, FILE, PORTAL, EVERY = "https://api.polymarket.us", "polymarket.json", "https://polymarket.us/developer", 300      # seconds between two looks at the balance
_s, _lock = requests.Session(), threading.RLock()
def _fresh(): return dict(money=None, at=0, trouble="")
_now = _fresh()

class Refused(Exception):
    """Polymarket answered, and the answer was no."""

def _signer(secret):
    try: raw = base64.b64decode("".join(str(secret).split()), validate=True)
    except (binascii.Error, ValueError): raw = b""
    if len(raw) not in (32, 64): raise ValueError("That doesn't look like a Secret Key. Copy all of it, exactly as Polymarket shows it")
    return ed25519.Ed25519PrivateKey.from_private_bytes(raw[:32])

def connected(): j = real_money._load(FILE); return bool(j.get("key_id") and j.get("secret"))

def headers(method, path, keys=None):
    """Polymarket's sign-in for one request. The path goes in without anything after a question mark."""
    j = keys or real_money._load(FILE)
    if not j.get("key_id") or not j.get("secret"): raise ValueError("No Polymarket account is connected")
    at = str(int(time.time()*1000)); return {"X-PM-Access-Key": j["key_id"], "X-PM-Timestamp": at, "X-PM-Signature": base64.b64encode(_signer(j["secret"]).sign((at+method+path).encode())).decode()}

def balance(keys=None):
    """(the dollars free to use, all the cash)."""
    path = "/v1/account/balances"; r = _s.get(SITE+path, headers=headers("GET", path, keys), timeout=8, allow_redirects=False)
    if r.status_code in (401, 403): raise Refused("Polymarket doesn't accept this key. Check that both parts belong together, that the key still exists, and that this Mac's clock is right")
    if r.status_code != 200: raise Refused(f"Polymarket said no ({r.status_code})")
    b = next((x for x in r.json().get("balances") or [] if x.get("currency") == "USD"), {}); return float(b.get("buyingPower") or 0), float(b.get("currentBalance") or 0)

def _why(e): return str(e) if isinstance(e, Refused) else "Polymarket isn't answering"

def connect(key_id, secret):
    """Saves the key only if Polymarket accepts it."""
    key_id, secret = str(key_id or "").strip(), "".join(str(secret or "").split())
    if not re.fullmatch(r"[\w.-]{8,100}", key_id, re.A): raise ValueError("That doesn't look like a Key ID")
    _signer(secret); keys = dict(key_id=key_id, secret=secret)
    try: money = balance(keys)
    except (Refused, requests.RequestException, ValueError, TypeError, AttributeError) as e: raise ValueError(f"Couldn't connect: {_why(e)}")
    with _lock: real_money._save(FILE, json.dumps(keys)); _now.update(money=money, at=time.time(), trouble="")

def forget():
    with _lock: (real_money.DIR/FILE).unlink(missing_ok=True); _now.update(_fresh())

def look(now=False):
    if not connected() or not now and time.time()-_now["at"] < EVERY: return
    try: new = dict(money=balance(), trouble="")
    except (Refused, requests.RequestException, ValueError, TypeError, AttributeError) as e: new = dict(money=None, trouble=_why(e))
    with _lock:
        if connected(): _now.update(new, at=time.time())

def watch():
    while True:
        try: look()
        except Exception as e: print(f"  Polymarket: {type(e).__name__}", flush=True)
        time.sleep(10)

def start(): threading.Thread(target=watch, daemon=True).start()

def press(j):
    """A button on the page. -> what the page shows next, with an error in plain words if it didn't work."""
    try:
        do = j.get("do")
        if do == "connect": connect(j.get("key_id"), j.get("secret")); print("  POLYMARKET connected, for reading only", flush=True)
        elif do == "check": look(now=True)
        elif do == "forget": forget(); print("  POLYMARKET disconnected", flush=True)
        else: raise ValueError("no such button")
    except (ValueError, OSError) as e: return dict(state(), error=str(e))
    return state()

def state():
    """What the page shows. The secret is never part of it."""
    return dict(connected=connected(), money=_now["money"], checked=_now["at"], trouble=_now["trouble"], where=PORTAL)

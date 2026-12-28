"""The bots and their page on an always-on server: python -m bot.cloud

Same bots, same page, still no real orders. What's different from the Mac: the page is reached through Cloudflare, which asks for a sign-in first.
This checks Cloudflare's signed note on every request, so only OWNER_EMAIL gets in, even if Cloudflare is ever set up wrong.
It changes nothing in view.py, so new features on the page show up here by themselves."""
import base64, io, json, os, socket, sys, threading, time, urllib.parse, zipfile, requests
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from . import view
from .strategy import ROOT
FILES, HEADER = ROOT/"bot"/"cloud_files", "Cf-Access-Jwt-Assertion"
STATIC = {"/icon.png": "image/png", "/app.webmanifest": "application/manifest+json"}
KEEP = [("data", "*.csv"), ("data", "*.json"), ("vault", "**/*.md"), ("vault", "**/*.svg")]      # what goes in the backup
SET, _keys, _lock, _seen = {}, dict(at=0, all={}), threading.Lock(), dict(key=None, state=None)

def settings(env=os.environ):
    """SITE_HOST bots.example.com, TEAM_DOMAIN name.cloudflareaccess.com, ACCESS_AUD, OWNER_EMAIL. Without all four it won't start."""
    out = {k: (env.get(k) or "").strip() for k in ("SITE_HOST", "TEAM_DOMAIN", "ACCESS_AUD", "OWNER_EMAIL")}; missing = [k for k, v in out.items() if not v]
    if missing: raise SystemExit(f"Missing settings: {', '.join(missing)}")
    return {**out, "SITE_HOST": out["SITE_HOST"].lower(), "OWNER_EMAIL": out["OWNER_EMAIL"].lower()}

def fetch_keys(): return requests.get(f"https://{SET['TEAM_DOMAIN']}/cdn-cgi/access/certs", timeout=5).json()["keys"]

def key(kid):
    """Cloudflare's public key with this id. It swaps keys every few weeks, so an unknown id means look again, at most every 30 seconds."""
    with _lock:
        if (kid not in _keys["all"] or time.time()-_keys["at"] > 86400) and time.time()-_keys["at"] > 30:
            _keys["at"] = time.time()
            try: _keys["all"] = {k["kid"]: k for k in fetch_keys()}
            except Exception as e: print(f"  sign-in keys: {type(e).__name__}", flush=True)
        return _keys["all"].get(kid)

def who(token):
    """The signed-in person's email, or None if the note is missing, fake, expired or meant for another site."""
    raw = lambda s: base64.urlsafe_b64decode(s+"="*(-len(s) % 4))
    try:
        head, body, sign = token.split("."); h, c = json.loads(raw(head)), json.loads(raw(body)); k = key(h["kid"]) if h["alg"] == "RS256" else None
        if not k: return None
        rsa.RSAPublicNumbers(*(int.from_bytes(raw(k[x]), "big") for x in "en")).public_key().verify(raw(sign), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
        aud, now = c["aud"] if isinstance(c["aud"], list) else [c["aud"]], time.time()
        return c["email"].lower() if c["iss"] == f"https://{SET['TEAM_DOMAIN']}" and SET["ACCESS_AUD"] in aud and c.get("nbf", 0)-60 <= now < c["exp"] else None
    except (InvalidSignature, ValueError, KeyError, TypeError, AttributeError): return None

def state(make=view.state):
    """All the owner's open devices share one copy of each update."""
    k = (getattr(view, "_count", [0])[0], int(time.time()))
    with _lock:
        if _seen["key"] != k: _seen.update(key=k, state=make())
        return _seen["state"]

def page():
    """The usual page, plus what a phone needs and what's different here."""
    return view.PAGE.read_text().replace("</style>", (FILES/"phone.css").read_text()+"</style>"+(FILES/"head.html").read_text(), 1)+(FILES/"tail.html").read_text()

def backup():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for folder, what in KEEP:
            for p in sorted((ROOT/folder).glob(what)): z.write(p, p.relative_to(ROOT))
    return out.getvalue()

def said(name):
    try: return (ROOT.parent/name).read_text().strip()
    except OSError: return ""

class Door(view.Handler):
    """The only way in from the internet, and only the owner gets through it."""
    email = None
    def local(self): return self.email is not None
    look_only = False
    def enter(self):
        email = who(self.headers.get(HEADER) or "") if (self.headers.get("Host") or "").split(":")[0].lower() == SET["SITE_HOST"] else None
        self.email = email if email == SET["OWNER_EMAIL"] else None; return self.email
    def do_POST(self):
        if not self.enter() or urllib.parse.urlparse(self.headers.get("Origin") or "").netloc.lower() != SET["SITE_HOST"]: return self.send_error(403)
        super().do_POST(); _seen["key"] = None
    def do_GET(self):
        if not self.enter(): return self.send_error(403)
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/": return self.reply(page().encode(), "text/html; charset=utf-8")
            if path in STATIC: return self.reply((FILES/path[1:]).read_bytes(), STATIC[path])
            if path == "/me": return self.reply(json.dumps(dict(version=said("version"), failed=said("failed"))).encode())
            if path == "/backup.zip": return self.reply(backup(), "application/zip")
        except (BrokenPipeError, ConnectionResetError): return
        super().do_GET()
    def end_headers(self):
        for k, v in (("X-Frame-Options", "DENY"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer")): self.send_header(k, v)
        super().end_headers()

def pulse():
    """Tells the server the bots are still looking at the market. If they hang for three minutes, it restarts them."""
    where = os.environ.get("NOTIFY_SOCKET")
    while where:
        if view.BEAT.exists() and time.time()-view.BEAT.stat().st_mtime < 60:
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s: s.connect("\0"+where[1:] if where[0] == "@" else where); s.send(b"WATCHDOG=1")
        time.sleep(20)

def start(port=None):
    """Takes the place of view.start()."""
    port = port or int(os.environ.get("PORT", 8080)); view.let_others_look = lambda *a: None; view.state = state      # no second door on the network
    view.serve(int(os.environ.get("INSIDE_PORT", view.PORT))).server_close(); s = view.Server(("127.0.0.1", port), Door)
    threading.Thread(target=s.serve_forever, daemon=True).start(); threading.Thread(target=pulse, daemon=True).start(); print(f"The page is ready for {SET['SITE_HOST']}", flush=True); return s

def main():
    from . import paper
    SET.update(settings()); (ROOT/"data").mkdir(exist_ok=True); view.start = start
    try: paper.run()
    except KeyboardInterrupt: print("\nStopped.")

if __name__ == "__main__": main()

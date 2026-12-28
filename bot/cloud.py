"""The bots and their page on an always-on server: python -m bot.cloud

Same bots, same page, still no real orders. What's different from the Mac: the page is reached through Tailscale, a private connection between the owner's own devices.
Nothing is open to the internet. Tailscale says who is asking on every request (and removes that note if a visitor wrote it), and only OWNER_LOGIN gets in.
It changes nothing in view.py, so new features on the page show up here by themselves."""
import io, json, os, socket, threading, time, urllib.parse, zipfile
from . import view
from .strategy import ROOT
FILES, HEADER = ROOT/"bot"/"cloud_files", "Tailscale-User-Login"
STATIC = {"/icon.png": "image/png", "/app.webmanifest": "application/manifest+json"}
KEEP = [("data", "*.csv"), ("data", "*.json"), ("vault", "**/*.md"), ("vault", "**/*.svg")]      # what goes in the backup
PLACE = "the server"      # what the page calls the computer it runs on
SET, _lock, _seen = {}, threading.Lock(), dict(key=None, state=None)

def settings(env=os.environ):
    """SITE_HOST bots.name.ts.net and OWNER_LOGIN, the owner's Tailscale sign-in. Without both it won't start."""
    out = {k: (env.get(k) or "").strip().lower() for k in ("SITE_HOST", "OWNER_LOGIN")}; missing = [k for k, v in out.items() if not v]
    if missing: raise SystemExit(f"Missing settings: {', '.join(missing)}")
    return out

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
    """The only way in. It listens on this server only, so every request comes through Tailscale."""
    owner = False
    def local(self): return self.owner
    def enter(self):
        got, host = self.headers.get_all(HEADER) or [], (self.headers.get("Host") or "").split(":")[0].lower()
        self.owner = bool(SET) and host == SET["SITE_HOST"] and len(got) == 1 and got[0].strip().lower() == SET["OWNER_LOGIN"]; return self.owner
    def do_POST(self):
        if not self.enter() or urllib.parse.urlparse(self.headers.get("Origin") or "").netloc.lower() != SET["SITE_HOST"]: return self.send_error(403)
        super().do_POST(); _seen["key"] = None
    def do_GET(self):
        if not self.enter(): return self.send_error(403)
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/": return self.reply(page().encode(), "text/html; charset=utf-8")
            if path in STATIC: return self.reply((FILES/path[1:]).read_bytes(), STATIC[path])
            if path == "/me": return self.reply(json.dumps(dict(place=PLACE, version=said("version"), failed=said("failed"), backup=said("backup"))).encode())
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
    SET.update(settings()); (ROOT/"data").mkdir(exist_ok=True); paper.only_one(); view.start = start
    try: paper.run()
    except KeyboardInterrupt: print("\nStopped.")

if __name__ == "__main__": main()

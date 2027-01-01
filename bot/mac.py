"""Keeps the bots running in the background on this Mac, without a Terminal window, and opens their page to the owner's own devices through Tailscale.

    python -m bot.mac install     start now and every time this Mac is logged in to
    python -m bot.mac remove      stop, and undo all of that
    python -m bot.mac status

It restarts the bots if they crash or freeze. When a new version is committed in this folder, it runs the tests first, then restarts into it. The bots still pause while the Mac sleeps."""
import csv, json, os, plistlib, signal, subprocess, sys, tempfile, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent; NAME = "local.kalshi-bots"; AGENT = Path.home()/"Library"/"LaunchAgents"/f"{NAME}.plist"; LOG = Path.home()/"Library"/"Logs"/"kalshi-bots.log"
PYTHON, BEAT, NOTE, PORT = ROOT/".venv"/"bin"/"python", ROOT/"data"/"alive", ROOT/"data"/"version.json", 8080
TAILSCALE = next((p for p in ("/usr/local/bin/tailscale", "/opt/homebrew/bin/tailscale", "/Applications/Tailscale.app/Contents/MacOS/Tailscale") if os.path.exists(p)), "tailscale")

SELF = Path(__file__).read_text()

def sh(*a, **k): return subprocess.run(a, capture_output=True, text=True, **k)
def say(x): print(f"{time.strftime('%b %-d %-I:%M:%S %p')} {x}", flush=True)
def git(*a, wait=30, **env): return sh("git", "-C", str(ROOT), *a, timeout=wait, env={**os.environ, "GIT_TERMINAL_PROMPT": "0", **env})

# ---- the bots and their two doors: this Mac at localhost:8777, the owner's other devices through Tailscale
def identity(text):
    """This Mac's Tailscale address and whose account it is. Only that person gets in."""
    d = json.loads(text); m = d["Self"]
    if m.get("Tags") or not m.get("DNSName"): raise ValueError("Tailscale isn't signed in with a personal account")
    return dict(SITE_HOST=m["DNSName"].rstrip("."), OWNER_LOGIN=d["User"][str(m["UserID"])]["LoginName"])

def far_door():
    """Tailscale may start after the bots do, so keep trying."""
    from . import cloud, view
    while True:
        try:
            cloud.SET.update(cloud.settings(identity(sh(TAILSCALE, "status", "--json", timeout=20).stdout))); s = view.Server(("127.0.0.1", PORT), cloud.Door)
            say(f"Your other devices can open https://{cloud.SET['SITE_HOST']}"); return s.serve_forever()
        except Exception as e: cloud.SET.clear(); say(f"The page isn't open to other devices yet: {type(e).__name__}"); time.sleep(30)

def bots():
    from . import cloud, paper, view
    cloud.PLACE, cloud.said = "your Mac", lambda name: note().get(name, ""); near, view.state = view.start, cloud.state
    def start(): near(); threading.Thread(target=far_door, daemon=True).start()
    view.start = start; paper.only_one(); paper.run()

# ---- the part that watches over them
def note(**change):
    try: d = json.loads(NOTE.read_text())
    except (OSError, ValueError): d = {}
    if change: d.update(change); NOTE.write_text(json.dumps(d))
    return d

def head():
    """The committed version, or None while someone is in the middle of editing the bots."""
    h = git("rev-parse", "HEAD"); clean = git("status", "--porcelain", "--", "bot", "tests")
    return h.stdout.strip() if h.returncode == 0 and clean.returncode == 0 and not clean.stdout.strip() else None

def tests_pass():
    try: return sh(str(PYTHON), "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests", cwd=ROOT, timeout=600).returncode == 0
    except subprocess.TimeoutExpired: return False

def offer_waiting():
    """A restart loses a limit offer that hasn't filled yet."""
    try: return any(not r["result"] and not r["seconds_to_fill"] for r in csv.DictReader(open(ROOT/"data"/"limit_test.csv")))
    except OSError: return False

class Keeper:
    """One look every 20 seconds. Freezes are counted in looks, not minutes, so waking from sleep isn't mistaken for one."""
    def __init__(s, launch=None): s.launch, s.child, s.version, s.bad, s.quiet, s.held = launch or s.begin, None, None, None, 0, 0
    def begin(s): return subprocess.Popen([str(PYTHON), "-u", "-m", "bot.mac", "bots"], cwd=ROOT)
    def stop(s):
        if s.child and s.child.poll() is None:
            s.child.terminate()
            try: s.child.wait(10)
            except subprocess.TimeoutExpired: s.child.kill(); s.child.wait()
    def start(s): s.stop(); s.quiet = s.held = 0; s.child = s.launch()
    def fresh(s):
        try: return time.time()-BEAT.stat().st_mtime < 60
        except OSError: return False
    def look(s):
        if s.child is None or s.child.poll() is not None:
            if s.child: say(f"The bots stopped ({s.child.returncode}), starting them again")
            s.version = s.version or head(); return s.start()
        s.quiet = 0 if s.fresh() else s.quiet+1
        if s.quiet >= 9: say("The bots froze, restarting them"); return s.start()
        new = head()
        if new and s.version is None: s.version = new
        if not new or new in (s.version, s.bad): return
        if offer_waiting() and s.held < 4: s.held += 1; return
        if not tests_pass(): s.bad = new; note(failed=f"its tests failed, {time.strftime('%b %-d, %-I:%M %p')}"); return say(f"Not using {new[:7]}: its tests failed")
        if head() != new: return      # changed again while testing
        s.version = new; note(version=time.strftime("%b %-d, %-I:%M %p"), failed=""); say(f"Now running {new[:7]}")
        if Path(__file__).read_text() != SELF: s.stop(); say("The part that watches over the bots changed too, so it restarts as well"); sys.exit(0)      # macOS starts it again within 30 seconds
        s.start()

def keep():
    k = Keeper()
    def bye(*_): k.stop(); sys.exit(0)
    signal.signal(signal.SIGTERM, bye); signal.signal(signal.SIGINT, bye); threading.Thread(target=copies, daemon=True).start()
    while True:
        try: k.look()
        except Exception as e: say(f"{type(e).__name__}: {e}")
        time.sleep(20)

# ---- copies of the bets on GitHub
KEEP = ["*_trades.csv", "rule_tests.csv", "limit_test.csv", "skipped_markets.csv", "*_looks.csv", "ai_log.csv", "ai_indicators.csv", "eagerness.json", "selling.json", "early_sales.csv", "changes.csv", "coach.json", "chance_learned.json", "view_markets.json", "prices/**/*", "evolve/*.txt", "evolve/*.json", "research/results.tsv", "research/exams.json", "research/versions/*.py"]      # in data/. The last five are what the research found. Never data/real, which is Sam's own trading
REPO, BRANCH, MINE = "SamZewdu/kalshi-bots", "bets-backup", "refs/backup/bets"
GH = next((p for p in ("/usr/local/bin/gh", "/opt/homebrew/bin/gh") if os.path.exists(p)), "gh")

def must(r):
    if r.returncode: raise RuntimeError((r.stderr.strip() or r.stdout.strip() or "failed").splitlines()[-1][:200])
    return r.stdout.strip()

def private(): return must(sh(GH, "repo", "view", REPO, "--json", "visibility", "-q", ".visibility", timeout=60)) == "PRIVATE"

def backup(where=f"https://github.com/{REPO}.git", safe=private):
    """Saves the bet files as a new version on their own branch. It never touches the files, the main branch or what the bots run, so it can't set off an update. True if there was something new."""
    login = ("-c", "credential.helper=", "-c", f"credential.helper=!{GH} auth git-credential"); data = ROOT/"data"
    files = sorted({str(p.relative_to(ROOT)) for g in KEEP for p in data.glob(g) if p.is_file() and not p.name.startswith(".") and p.relative_to(data).parts[0] != "real"})
    if not safe(): raise RuntimeError("the repository isn't private, so nothing was sent")
    if git("rev-parse", "-q", "--verify", MINE).returncode: git(*login, "fetch", "-q", where, f"refs/heads/{BRANCH}:{MINE}", wait=300)      # a new Mac carries on from the last copy
    old = git("rev-parse", "-q", "--verify", MINE).stdout.strip()
    with tempfile.TemporaryDirectory() as t:
        own = dict(GIT_INDEX_FILE=f"{t}/index"); must(git("add", "-f", "--", *files, wait=120, **own)); tree = must(git("write-tree", **own))
    if old and must(git("rev-parse", f"{old}^{{tree}}")) == tree: new = None
    else: new = must(git("commit-tree", tree, *(("-p", old) if old else ()), "-m", f"Bets up to {time.strftime('%b %-d, %-I:%M %p')}")); must(git("update-ref", MINE, new))
    must(git(*login, "push", "-q", where, f"{MINE}:refs/heads/{BRANCH}", wait=300)); git("gc", "--auto", "--quiet", wait=300); return bool(new)

def copies(every=3600):
    """Once an hour. If one fails, for example with no internet, it tries again in five minutes."""
    while True:
        try: new = backup(); note(backup=time.strftime("%b %-d, %-I:%M %p")); say("Bets copied to GitHub" if new else "Bets on GitHub are already up to date"); wait = every
        except Exception as e: say(f"The bets weren't copied to GitHub: {e}"); wait = 300
        time.sleep(wait)

# ---- switching it on and off
def agent():
    """Python itself is what macOS starts, so that it can ask once for permission to use the Desktop folder."""
    code = f"import os, sys; os.chdir({str(ROOT)!r}); sys.path.insert(0, {str(ROOT)!r}); from bot import mac; mac.keep()"
    return dict(Label=NAME, ProgramArguments=[f"{sys.base_prefix}/bin/python{sys.version_info[0]}.{sys.version_info[1]}", "-u", "-c", code], RunAtLoad=True, KeepAlive=True, ThrottleInterval=30, ExitTimeOut=20, ProcessType="Interactive", StandardOutPath=str(LOG), StandardErrorPath=str(LOG))

def install():
    from . import paper
    lock = paper.only_one(); lock.close()      # refuses while the bots are running in a Terminal
    if sh("pgrep", "-f", "--", "-m bot paper").stdout.strip(): sys.exit("The bots are still running in a Terminal. Stop them there first.")
    AGENT.parent.mkdir(exist_ok=True); AGENT.write_bytes(plistlib.dumps(agent())); me = f"gui/{os.getuid()}"
    sh("launchctl", "bootout", f"{me}/{NAME}"); time.sleep(1); r = sh("launchctl", "bootstrap", me, str(AGENT))
    if r.returncode: sys.exit(f"macOS didn't start it: {r.stderr.strip()}")
    r = sh(TAILSCALE, "serve", "--bg", str(PORT), timeout=60); print(r.stdout+r.stderr); print("The bots now run in the background. If macOS asks to let Python use the Desktop folder, choose Allow.")

def remove():
    sh("launchctl", "bootout", f"gui/{os.getuid()}/{NAME}"); AGENT.unlink(missing_ok=True); sh(TAILSCALE, "serve", "--https=443", "off", timeout=60); print("Stopped, and it won't start by itself again.")

def status():
    r = sh("launchctl", "print", f"gui/{os.getuid()}/{NAME}"); print("Running in the background" if "state = running" in r.stdout else "Not running in the background"); print(sh(TAILSCALE, "serve", "status", timeout=20).stdout)
    if LOG.exists(): print("".join(LOG.open(errors="replace").readlines()[-12:]))

if __name__ == "__main__": dict(bots=bots, install=install, remove=remove, status=status)[sys.argv[1] if len(sys.argv) > 1 else "status"]()

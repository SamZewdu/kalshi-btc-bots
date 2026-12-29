import json, os, time, pytest
from bot import mac, paper, view

class Child:
    def __init__(s): s.returncode = None
    def poll(s): return s.returncode
    def terminate(s): s.returncode = -15
    def wait(s, t=None): return s.returncode

@pytest.fixture
def k(monkeypatch, tmp_path):
    monkeypatch.setattr(mac, "BEAT", tmp_path/"alive"); monkeypatch.setattr(mac, "NOTE", tmp_path/"v.json"); monkeypatch.setattr(mac, "offer_waiting", lambda: False)
    monkeypatch.setattr(mac, "head", lambda: "a"); monkeypatch.setattr(mac, "tests_pass", lambda: True); made = []; x = mac.Keeper(lambda: made.append(Child()) or made[-1]); x.made = made
    (tmp_path/"alive").touch(); x.look(); return x

def test_starts_again_after_a_crash(k): k.look(); assert len(k.made) == 1; k.child.returncode = 1; k.look(); assert len(k.made) == 2

def test_restarts_when_frozen_but_not_after_sleep(k):
    old = time.time()-9999; os.utime(mac.BEAT, (old, old))
    for _ in range(3): k.look()
    mac.BEAT.touch(); k.look(); assert len(k.made) == 1 and k.quiet == 0      # it was only the Mac waking up
    os.utime(mac.BEAT, (old, old))
    for _ in range(9): k.look()
    assert len(k.made) == 2 and k.made[0].returncode == -15

def test_a_new_version_has_to_pass_its_tests(k, monkeypatch):
    monkeypatch.setattr(mac, "head", lambda: "b"); monkeypatch.setattr(mac, "tests_pass", lambda: False); k.look(); k.look(); assert len(k.made) == 1 and "tests failed" in mac.note()["failed"]
    monkeypatch.setattr(mac, "head", lambda: "c"); monkeypatch.setattr(mac, "tests_pass", lambda: True); k.look(); assert len(k.made) == 2 and k.version == "c" and mac.note()["failed"] == ""

def test_leaves_half_finished_edits_alone(k, monkeypatch): monkeypatch.setattr(mac, "head", lambda: None); k.look(); assert len(k.made) == 1

def test_tailscale_identity():
    d = dict(Self=dict(DNSName="mac.tail1.ts.net.", UserID=7), User={"7": dict(LoginName="me@x.com")}); assert mac.identity(json.dumps(d)) == dict(SITE_HOST="mac.tail1.ts.net", OWNER_LOGIN="me@x.com")
    d["Self"]["Tags"] = ["tag:x"]
    with pytest.raises(ValueError): mac.identity(json.dumps(d))

def test_two_copies_cant_run(tmp_path):
    a = paper.only_one(tmp_path/"l")
    with pytest.raises(SystemExit): paper.only_one(tmp_path/"l")
    a.close(); paper.only_one(tmp_path/"l").close()

def test_page_opens_once_the_old_one_closes(monkeypatch):
    n, opened = [0], []; monkeypatch.setattr(view.time, "sleep", lambda s: None)
    def serve():
        n[0] += 1
        if n[0] < 3: raise OSError
        return type("S", (), dict(serve_forever=lambda s: opened.append(1)))()
    monkeypatch.setattr(view, "serve", serve); view.start(); end = time.time()+3
    while not opened and time.time() < end: pass
    assert opened

def test_backup_keeps_the_bets_and_nothing_private(tmp_path, monkeypatch):
    run = lambda *a: mac.must(mac.sh(*a)); root, far, back = tmp_path/"r", tmp_path/"far.git", tmp_path/"back"; (root/"data"/"real").mkdir(parents=True); (root/"data"/"prices").mkdir(); run("git", "init", "-q", "-b", "main", str(root)); run("git", "init", "-q", "--bare", str(far))
    monkeypatch.setattr(mac, "ROOT", root)
    for k in ("user.name", "user.email"): run("git", "-C", str(root), "config", k, "x")
    (root/".gitignore").write_text("data/\n"); (root/"code.py").write_text("1"); run("git", "-C", str(root), "add", "-A"); run("git", "-C", str(root), "commit", "-qm", "code"); before = mac.head(), run("git", "-C", str(root), "status", "--porcelain")
    for f in ("paper_trades.csv", "real/kalshi_trades.csv", "real/x.csv", "live.csv", "prices/a.csv", "evolve/study.txt", "research/results.tsv", "research/learn.parquet"): (root/"data"/f).parent.mkdir(exist_ok=True); (root/"data"/f).write_text(f)
    with pytest.raises(RuntimeError): mac.backup(str(far), lambda: False)
    assert mac.sh("git", "-C", str(far), "rev-parse", "-q", "--verify", mac.BRANCH).returncode      # nothing left while it wasn't private
    assert mac.backup(str(far), lambda: True) is True and mac.backup(str(far), lambda: True) is False
    (root/"data"/"paper_trades.csv").write_text("more"); assert mac.backup(str(far), lambda: True) is True
    assert run("git", "-C", str(far), "ls-tree", "-r", "--name-only", mac.BRANCH).split() == ["data/evolve/study.txt", "data/paper_trades.csv", "data/prices/a.csv", "data/research/results.tsv"] and run("git", "-C", str(far), "rev-list", "--count", mac.BRANCH) == "2"
    run("git", "clone", "-q", "-b", mac.BRANCH, str(far), str(back)); assert (back/"data"/"paper_trades.csv").read_text() == "more" and before == (mac.head(), run("git", "-C", str(root), "status", "--porcelain"))
    run("git", "-C", str(root), "update-ref", "-d", mac.MINE); (root/"data"/"paper_trades.csv").write_text("new Mac"); assert mac.backup(str(far), lambda: True) and run("git", "-C", str(far), "rev-list", "--count", mac.BRANCH) == "3"

def test_the_watcher_restarts_itself_when_it_changed(k, monkeypatch):
    monkeypatch.setattr(mac, "head", lambda: "b"); monkeypatch.setattr(mac, "SELF", "older")
    with pytest.raises(SystemExit): k.look()
    assert k.made[0].returncode == -15 and len(k.made) == 1

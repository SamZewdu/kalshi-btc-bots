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

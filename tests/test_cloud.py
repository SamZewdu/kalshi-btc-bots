import base64, http.client, io, json, threading, time, zipfile, pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from bot import cloud, eager, view
PRIVATE, OTHER = (rsa.generate_private_key(65537, 2048) for _ in range(2)); b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
SITE = dict(SITE_HOST="bots.example.com", TEAM_DOMAIN="team.cloudflareaccess.com", ACCESS_AUD="aud1", OWNER_EMAIL="Owner@Example.com")

def note(key=PRIVATE, alg="RS256", **change):
    c = {**dict(aud=["aud1"], iss="https://team.cloudflareaccess.com", exp=time.time()+600, nbf=time.time()-5, email="owner@example.com"), **change}
    x = b64(json.dumps(dict(alg=alg, kid="k1")).encode())+"."+b64(json.dumps(c).encode()); return x+"."+b64(key.sign(x.encode(), padding.PKCS1v15(), hashes.SHA256()))

@pytest.fixture
def ask(monkeypatch, tmp_path):
    n = PRIVATE.public_key().public_numbers(); jwk = dict(kid="k1", n=b64(n.n.to_bytes(256, "big")), e=b64(n.e.to_bytes(3, "big")))
    monkeypatch.setattr(cloud, "SET", cloud.settings(SITE)); monkeypatch.setattr(cloud, "_keys", dict(at=0, all={})); monkeypatch.setattr(cloud, "fetch_keys", lambda: [jwk])
    monkeypatch.setattr(eager, "FILE", tmp_path/"eager.json"); monkeypatch.setattr(view, "state", lambda: dict(x=1)); monkeypatch.setattr(cloud, "ROOT", tmp_path)
    (tmp_path/"data").mkdir(); (tmp_path/"data"/"a.csv").write_text("1"); (tmp_path/"data"/"big.parquet").write_text("1")
    s = view.Server(("127.0.0.1", 0), cloud.Door); threading.Thread(target=s.serve_forever, daemon=True).start()
    def go(path="/state?after=x", token=None, host="bots.example.com", post=None, origin="https://bots.example.com"):
        c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=10); h = {"Host": host, **({cloud.HEADER: token} if token else {}), **({"X-Bots": "1", "Origin": origin} if post else {})}
        c.request("POST" if post else "GET", path, json.dumps(post) if post else None, h); r = c.getresponse(); return r.status, r.read()
    yield go; s.shutdown()

def test_only_the_owner_gets_in(ask):
    assert ask(token=note())[0] == 200
    for bad in (None, "x", "a.b.c", note(OTHER), note(alg="none"), note(aud=["other"]), note(iss="https://evil.cloudflareaccess.com"), note(exp=time.time()-1), note(nbf=time.time()+900), note(email=None), note(email="friend@example.com")):
        for path in ("/", "/state", "/me", "/backup.zip", "/icon.png"): assert ask(path, bad)[0] == 403
    assert ask(token=note(), host="localhost")[0] == 403 and ask("/eager", None, post=dict(bot="main", level=1))[0] == 403

def test_the_owner_can_change_things(ask):
    move, guest = dict(bot="main", level=1), note(email="friend@example.com")
    assert json.loads(ask(token=note())[1])["look_only"] is False
    assert ask("/eager", guest, post=move)[0] == 403 and ask("/eager", note(), post=move, origin="https://evil.com")[0] == 403 and eager.levels()["main"] == 2
    assert ask("/eager", note(), post=move)[0] == 200 and eager.levels()["main"] == 1
    assert zipfile.ZipFile(io.BytesIO(ask("/backup.zip", note())[1])).namelist() == ["data/a.csv"]

def test_page_has_the_server_parts(ask):
    p = ask("/", note())[1].decode(); assert "app.webmanifest" in p and 'id="server"' in p and ask("/app.webmanifest", note())[0] == 200

def test_wont_start_half_set_up():
    with pytest.raises(SystemExit, match="ACCESS_AUD"): cloud.settings({**SITE, "ACCESS_AUD": ""})

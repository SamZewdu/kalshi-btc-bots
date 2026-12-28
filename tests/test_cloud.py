import http.client, io, json, threading, zipfile, pytest
from bot import cloud, eager, view
SITE = dict(SITE_HOST="bots.tail1.ts.net", OWNER_LOGIN="Owner@Example.com"); ME = "owner@example.com"

@pytest.fixture
def ask(monkeypatch, tmp_path):
    monkeypatch.setattr(cloud, "SET", cloud.settings(SITE))
    monkeypatch.setattr(eager, "FILE", tmp_path/"eager.json"); monkeypatch.setattr(view, "state", lambda: dict(x=1)); monkeypatch.setattr(cloud, "ROOT", tmp_path)
    (tmp_path/"data").mkdir(); (tmp_path/"data"/"a.csv").write_text("1"); (tmp_path/"data"/"big.parquet").write_text("1")
    s = view.Server(("127.0.0.1", 0), cloud.Door); threading.Thread(target=s.serve_forever, daemon=True).start()
    def go(path="/state?after=x", token=None, host="bots.tail1.ts.net", post=None, origin="https://bots.tail1.ts.net"):
        c = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=10); h = {"Host": host, **({cloud.HEADER: token} if token else {}), **({"X-Bots": "1", "Origin": origin} if post else {})}
        c.request("POST" if post else "GET", path, json.dumps(post) if post else None, h); r = c.getresponse(); return r.status, r.read()
    yield go; s.shutdown()

def test_only_the_owner_gets_in(ask):
    assert ask(token=ME)[0] == 200
    for bad in (None, "", "x", "friend@example.com", "owner@example.com.evil.com", "owner@example.com, friend@example.com"):
        for path in ("/", "/state", "/me", "/backup.zip", "/icon.png"): assert ask(path, bad)[0] == 403
    assert ask(token=ME, host="localhost")[0] == 403 and ask("/eager", None, post=dict(bot="main", level=1))[0] == 403 and ask("/eager", "friend@example.com", post=dict(bot="main", level=1))[0] == 403

def test_page_is_only_offered_to_this_server(monkeypatch):
    made = []; monkeypatch.setattr(view, "serve", lambda port: type("S", (), dict(server_close=lambda self: None))()); monkeypatch.setattr(view, "Server", lambda at, door: made.append(at) or type("S", (), dict(serve_forever=lambda self: None))())
    monkeypatch.setattr(view, "state", view.state); monkeypatch.setattr(view, "let_others_look", view.let_others_look); monkeypatch.setattr(cloud, "SET", cloud.settings(SITE)); cloud.start(1234); assert made == [("127.0.0.1", 1234)]

def test_the_owner_can_change_things(ask):
    move = dict(bot="main", level=1)
    assert json.loads(ask(token=ME)[1])["look_only"] is False
    assert ask("/eager", ME, post=move, origin="https://evil.com")[0] == 403 and eager.levels()["main"] == 2
    assert ask("/eager", ME, post=move)[0] == 200 and eager.levels()["main"] == 1
    assert zipfile.ZipFile(io.BytesIO(ask("/backup.zip", ME)[1])).namelist() == ["data/a.csv"]

def test_page_has_the_server_parts(ask):
    p = ask("/", ME)[1].decode(); assert "app.webmanifest" in p and 'id="server"' in p and ask("/app.webmanifest", ME)[0] == 200

def test_wont_start_half_set_up():
    with pytest.raises(SystemExit, match="OWNER_LOGIN"): cloud.settings({**SITE, "OWNER_LOGIN": ""})

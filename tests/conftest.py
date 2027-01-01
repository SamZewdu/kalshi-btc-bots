import pytest
@pytest.fixture(autouse=True)
def _no_real_money(tmp_path, monkeypatch):
    """No test can see the owner's Kalshi key or reach the account: these tests also run by themselves on the Mac that bets."""
    from bot import polymarket, real_money, selling
    monkeypatch.setattr(selling, "FILE", tmp_path/"selling.json"); monkeypatch.setattr(selling, "CSV", tmp_path/"early_sales.csv"); monkeypatch.setattr(selling, "PAGE", tmp_path/"switches.md")
    def never(*a, **k): raise AssertionError("a test tried to reach the real account")
    monkeypatch.setattr(real_money, "DIR", tmp_path/"kalshi-bots"); monkeypatch.setattr(real_money._s, "send", never); monkeypatch.setattr(polymarket._s, "send", never); monkeypatch.setattr(polymarket, "_now", polymarket._fresh()); monkeypatch.setattr(real_money, "_now", real_money._fresh())

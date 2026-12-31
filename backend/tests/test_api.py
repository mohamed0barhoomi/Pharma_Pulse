import json

from conftest import TEST_PASSWORD
from fastapi.testclient import TestClient

PAGES = ["overview", "sales", "payments", "suppliers", "pricing", "cash", "customers", "stock"]


def test_everything_needs_sign_in():
    from app.main import app
    with TestClient(app, base_url="http://localhost") as anon:
        for method, url in [("get", "/api/meta"), ("post", "/api/bi/sales"), ("get", "/api/ml/models"), ("get", "/api/sync/status"),
                            ("get", "/api/stream"), ("post", "/api/rafi9/chat"), ("post", "/api/ml/category/predict")]:
            assert getattr(anon, method)(url).status_code == 401, url


def test_sign_in_rules(client):
    from app.main import app
    assert client.post("/api/auth/setup", json={"password": "another-password"}).status_code == 409  # cannot be replaced from outside
    with TestClient(app, base_url="http://localhost") as c:
        assert c.post("/api/auth/login", json={"password": "wrong"}).status_code == 401
        r = c.post("/api/auth/login", json={"password": TEST_PASSWORD})
        assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower() and "samesite=strict" in r.headers["set-cookie"].lower()
        assert c.get("/api/meta").status_code == 200
        assert c.post("/api/bi/sales", json={}, headers={"origin": "http://evil.example"}).status_code == 403
        c.post("/api/auth/logout")
        assert c.get("/api/meta").status_code == 401


def test_unknown_host_is_refused(client):
    assert client.get("/api/health", headers={"host": "evil.example"}).status_code == 400


def test_no_secret_leaves_the_server(client):
    from app.config import settings
    blob = json.dumps([client.get("/api/meta").json(), client.get("/api/sync/status").json(), client.get("/api/rafi9/status").json()])
    assert "Trusted_Connection" not in blob and "DRIVER=" not in blob and "sk-ant" not in blob
    assert settings.ro_user not in blob


def test_pages_render_with_every_visual(client):
    expected = {"overview": 4, "sales": 6, "payments": 6, "suppliers": 6, "pricing": 4, "cash": 5, "customers": 5, "stock": 6}
    for p in PAGES:
        d = client.post(f"/api/bi/{p}", json={}).json()
        assert len(d["visuals"]) == expected[p] and len(d["kpis"]) + len(d.get("pulse") or []) >= (5 if p == "overview" else 6), p   # the overview shows its five measures in the top strip
        assert d["headline"]["en"] and d["headline"]["fr"] and d["as_of"]
        for v in d["visuals"]:
            assert v["title"]["en"] and v["title"]["fr"], v["id"]
    assert client.post("/api/bi/nope", json={}).status_code == 404


def test_filters_change_the_numbers(client):
    a = client.post("/api/bi/sales", json={}).json()["kpis"][0]["value"]
    b = client.post("/api/bi/sales", json={"filters": {"from": "2025-01-01", "to": "2025-01-31"}}).json()["kpis"][0]["value"]
    assert 0 < b < a


def test_long_tables_are_paged_and_sorted(client):
    d = client.post("/api/bi/pricing", json={}).json()
    t = next(v for v in d["visuals"] if v["id"] == "pricing_review")
    assert t["paged"] and len(t["rows"]) == t["page_size"] < t["total"]
    r = client.post("/api/bi/pricing/table", json={"visual": "pricing_review", "sort": "rev", "dir": "desc", "limit": 5}).json()
    revs = [x["rev"] for x in r["rows"]]
    assert revs == sorted(revs, reverse=True) and r["total"] == t["total"]
    s = client.post("/api/bi/pricing/table", json={"visual": "pricing_review", "search": "citral"}).json()
    assert 0 < s["total"] < t["total"] and all("citral" in x["product"].lower() for x in s["rows"])


def test_sync_status(client):
    s = client.get("/api/sync/status").json()
    assert s["state"] in ("live", "starting") and s["tables_watched"] == 19 and len(s["tables"]) == 19
    assert client.post("/api/sync/check").json()["state"] == "live"


def test_rafi9_without_key_says_so_and_invents_nothing(client, monkeypatch):
    from app.config import Settings
    monkeypatch.setattr(Settings, "api_key", property(lambda self: ""))
    r = client.post("/api/rafi9/chat", json={"message": "What is the revenue?", "conversation": "testtesttest"})
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert events == [{"type": "setup"}]

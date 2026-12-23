"""Speed work: things are prepared ahead, but the figures stay exactly what a direct calculation gives."""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

from app import warm
from app.bi import pages
from app.ml import registry
from app.store import pages_for, store
from app.sync import watcher

BACKEND = Path(__file__).resolve().parents[1]


def wait_for(test, seconds=90.0):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(0.05)
    return False


def test_the_server_starts_without_loading_the_claude_library():
    """It used to cost several seconds at every start. It is now loaded in the background, on first use."""
    out = subprocess.run([sys.executable, "-c", "import sys; import app.main; print('anthropic' in sys.modules)"],
                         cwd=BACKEND, capture_output=True, text=True, timeout=120)
    assert out.stdout.strip().splitlines()[-1] == "False", out.stderr[-400:]
    from app.rafi9 import agent
    assert agent.anthropic.AsyncAnthropic.__name__ == "AsyncAnthropic"        # and it is there the moment Rafik needs it
    assert issubclass(agent.anthropic.RateLimitError, Exception)


def test_everything_is_ready_before_the_first_click(client):
    assert wait_for(lambda: warm.state["ready"]), warm.state
    assert client.get("/api/health").json()["ready"] is True
    version = store.version
    for page in pages.PAGES:                                                   # every page, default view, already calculated
        assert (page, version, "{}") in pages._cache, page
    assert registry.load.cache_info().currsize >= 2                            # the model files are already open
    assert all(isinstance(ms, int) for ms in warm.state["steps"].values()), warm.state["steps"]   # no step was skipped


def test_the_page_sent_is_exactly_the_page_calculated(client, model):
    for page in pages.PAGES:
        for filters in ({}, {"from": "2025-01-01", "to": "2025-01-31"}):
            r = client.post(f"/api/bi/{page}", json={"filters": filters})
            assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
            assert r.headers["cache-control"] == "no-store"
            direct = json.loads(json.dumps(pages.slim(pages.build(page, filters, model))))
            assert r.json() == direct, (page, filters)
            assert r.json()["version"] == store.version
    assert client.post("/api/bi/nothing", json={}).status_code == 404
    sent = [v for page in pages.PAGES for v in client.post(f"/api/bi/{page}", json={}).json()["visuals"] if v.get("paged")]
    assert sent and all(len(v["rows"]) <= 60 < v["total"] for v in sent)        # long tables still travel page by page


def test_two_requests_at_the_same_moment_calculate_once(model, monkeypatch):
    calls = []
    real = pages.PAGES["cash"]

    def slow(m, F, raw):
        calls.append(1)
        time.sleep(0.25)
        return real(m, F, raw)

    monkeypatch.setitem(pages.PAGES, "cash", slow)
    filters = {"from": "2024-12-01", "to": "2024-12-09"}                         # a view nobody asked before
    got = []
    threads = [threading.Thread(target=lambda: got.append(pages.build("cash", filters, model))) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(calls) == 1 and len(got) == 4 and all(g is got[0] for g in got)


def test_after_a_change_the_pages_are_rebuilt_on_the_new_version(client):
    """Same trick as the sync test: one table is believed changed. The pages it feeds must be ready on the new version,
    and the old version must never be sent again."""
    assert wait_for(lambda: warm.state["ready"])
    key = next(k for k in watcher.fingerprints if k[1] == "payment")
    watcher.fingerprints[key] = ("0", "0")
    before, runs = store.version, warm.state["runs"]
    changed = watcher.check(force_full=True)
    assert store.version == before + 1 and "pay_lines" in changed
    affected = pages_for(changed)
    assert {"payments", "cash"} <= set(affected)
    assert client.post("/api/bi/payments", json={}).json()["version"] == store.version      # asked at once: already the new version
    assert wait_for(lambda: warm.state["runs"] > runs, 60), warm.state
    for page in affected:
        assert (page, store.version, "{}") in pages._cache, page
    assert watcher.check(force_full=True) == []


def test_the_menu_does_not_wait_for_the_models(client):
    names = client.get("/api/meta").json()["models"]
    assert names == [{"key": m["key"], "page": m["page"], "title": m["title"]} for m in registry.catalogue()]
    assert [p["id"] for p in client.get("/api/meta").json()["pages"]] == list(pages.PAGES)


def test_compressed_answers_are_still_complete(client):
    r = client.post("/api/bi/pricing", json={}, headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip" and r.json()["id"] == "pricing"

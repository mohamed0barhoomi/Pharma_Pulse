"""Gets things ready before they are asked for, so the first click is as fast as the hundredth.

Nothing here invents or stores business data: it only runs, a little earlier and in the background, the very same
calculations a page request would run (same SQL Server copy, same data version, same cache). When SQL Server
changes, the watcher calls `after_load` again and the affected pages are rebuilt on the new version.
"""
import logging
import threading
import time

log = logging.getLogger("uvicorn.error")
state = {"ready": False, "started": None, "seconds": None, "steps": {}, "runs": 0}
_one = threading.Lock()


def _step(name: str, fn):
    t = time.perf_counter()
    try:
        fn()
        state["steps"][name] = round((time.perf_counter() - t) * 1000)
    except Exception as exc:  # warming is a comfort: a failure here must never stop the website
        state["steps"][name] = f"skipped: {type(exc).__name__}"
        log.info("warm-up step %s skipped: %s", name, str(exc)[:160])


def build_pages(page_ids=None):
    """Default view (no filter) of the given pages, on the current data version."""
    from .bi import pages
    from .store import store
    m = store.model()
    for p in page_ids or list(pages.PAGES):
        pages.build(p, None, m)
        pages.body(p, None, m)


def _models():
    from .ml import paymodels, registry
    registry.catalogue()   # loads every delivered model file once
    paymodels.tables()     # the payment models' tables for the current data version


def _claude():
    from .rafi9 import agent
    agent.anthropic.AsyncAnthropic  # noqa: B018  (first use = the slow import, done here instead of in the first chat)


def _everything():
    with _one:
        t = time.perf_counter()
        state.update(started=time.time())
        _step("first page", lambda: build_pages(["overview"]))
        _step("other pages", build_pages)
        _step("models", _models)
        _step("assistant", _claude)
        state.update(ready=True, seconds=round(time.perf_counter() - t, 2), runs=state["runs"] + 1)
        log.info("warm-up done in %.1f s: %s", state["seconds"], state["steps"])


def _refresh(page_ids, keys):
    with _one:
        _step("pages after a change", lambda: build_pages(page_ids))
        if "pay_lines" in keys:
            _step("payment tables after a change", lambda: __import__("app.ml.paymodels", fromlist=["tables"]).tables())
        state["runs"] += 1


def after_load(keys, first_load: bool):
    """Called by the watcher each time data was (re)loaded from SQL Server. Returns at once: the work runs in the background."""
    if first_load:
        threading.Thread(target=_everything, name="warm-up", daemon=True).start()
    elif keys:
        from .store import pages_for
        threading.Thread(target=_refresh, args=(pages_for(keys), set(keys)), name="warm-refresh", daemon=True).start()

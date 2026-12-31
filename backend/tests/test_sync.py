"""Live sync: the watcher sees a change, reloads only what changed and tells the open pages.

This file never writes to SQL Server. The end-to-end proof with a real change is tools/sync_test.py."""
from app.store import DATASETS, PAGE_DATASETS, physical_tables, pages_for, store
from app.sync import watcher


def test_every_page_table_is_watched(client):
    watched = {(t["database"], t["table"]) for t in client.get("/api/sync/status").json()["tables"]}
    assert watched == set(physical_tables()) and len(watched) == 19
    assert set(PAGE_DATASETS) == {"overview", "sales", "payments", "suppliers", "pricing", "cash", "customers", "stock"}
    for page, keys in PAGE_DATASETS.items():
        assert keys and set(keys) <= set(DATASETS), page


def test_no_change_means_no_reload(client):
    version = store.version
    assert watcher.check(force_full=True) == []
    assert store.version == version and watcher.status()["state"] == "live"


def test_a_changed_fingerprint_reloads_and_notifies(client):
    """Pretends one table had another fingerprint a moment ago: the next check must treat it as changed."""
    key = next(k for k in watcher.fingerprints if k[1] == "DIM_PAYMENT_MODE")
    real = watcher.fingerprints[key]
    watcher.fingerprints[key] = ("0", "0")
    version = store.version
    changed = watcher.check(force_full=True)
    assert watcher.fingerprints[key] == real                  # the real fingerprint is back
    assert changed == sorted(set(watcher.tables[key])) and store.version == version + 1
    event = client.get("/api/sync/status").json()["changes"][0]                    # this is what is pushed to the open pages
    assert event["type"] == "data" and event["version"] == store.version
    assert event["tables"] == [f"{key[0]}.{key[1]}"] and event["pages"] == pages_for(changed) and "payments" in event["pages"]
    assert watcher.check(force_full=True) == []               # and nothing more on the next check

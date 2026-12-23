"""Live synchronisation with SQL Server.

How a change made in SSMS (or by an SSIS package) reaches the screen:
  1. every SYNC_INTERVAL_SECONDS the watcher asks SQL Server for each table's row count and last write time
     (system views only: no trigger, no extra table, nothing added to the databases);
  2. a table that moved is confirmed with a content fingerprint, then reloaded;
  3. the data version goes up and every open browser is told through Server-Sent Events which pages are affected;
  4. as a safety net, the fingerprint of every table is checked every SYNC_FULL_CHECK_SECONDS.
"""
import asyncio
import json
import threading
import time

from . import db
from .config import settings
from .store import DATASETS, pages_for, physical_tables, store

SIGNATURE_SQL = """SELECT t.name,
       (SELECT SUM(p.row_count) FROM sys.dm_db_partition_stats p WHERE p.object_id = t.object_id AND p.index_id IN (0, 1)) AS n,
       (SELECT MAX(u.last_user_update) FROM sys.dm_db_index_usage_stats u WHERE u.database_id = DB_ID() AND u.object_id = t.object_id) AS upd,
       t.modify_date
FROM sys.tables t"""


class Broker:
    """Fan-out of events to every connected browser (one asyncio queue per client)."""

    def __init__(self):
        self.loop = None
        self.clients: set[asyncio.Queue] = set()

    def publish(self, event: dict):
        if self.loop is None:
            return
        data = json.dumps(event, default=str)
        for q in list(self.clients):
            self.loop.call_soon_threadsafe(q.put_nowait, data)

    def subscribe(self) -> asyncio.Queue:
        q = asyncio.Queue(maxsize=200)
        self.clients.add(q)
        return q

    def unsubscribe(self, q):
        self.clients.discard(q)


class Watcher:
    def __init__(self):
        self.tables = physical_tables()
        self.signatures: dict = {}
        self.fingerprints: dict = {}
        self.state = "starting"
        self.error = None
        self.last_check = None
        self.last_change = None
        self.last_full = 0.0
        self.changes: list = []  # recent change log, newest first
        self.fast_path = True
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.broker = Broker()
        self.after_load: list = []  # called with (dataset keys, first_load) each time data was read from SQL Server

    # -- reading SQL Server -------------------------------------------------
    def _read_signatures(self) -> dict:
        sig = {}
        for database in {d for d, _ in self.tables}:
            df = db.query(database, SIGNATURE_SQL, readonly=False)
            for r in df.itertuples():
                if (database, r.name) in self.tables:
                    sig[(database, r.name)] = (int(r.n or 0), str(r.upd), str(r.modify_date))
        return sig

    def _fingerprint(self, database: str, table: str):
        df = db.query(database, f"SELECT COUNT_BIG(*) AS n, CHECKSUM_AGG(BINARY_CHECKSUM(*)) AS c FROM dbo.[{table}]")
        return int(df.n[0]), None if df.c[0] is None else int(df.c[0])

    # -- one check ----------------------------------------------------------
    def check(self, force_full: bool = False) -> list:
        """Returns the dataset keys that changed. Safe to call from any thread."""
        with self._lock:
            now = time.time()
            if not force_full and self.last_check and now - self.last_check < 0.4:
                return []
            try:
                full = force_full or not self.fast_path or now - self.last_full >= settings.sync_full_check
                suspects = list(self.tables) if full else []
                if not full:
                    try:
                        sig = self._read_signatures()
                    except db.DatabaseUnavailable:
                        raise
                    suspects = [t for t, s in sig.items() if self.signatures.get(t) != s]
                    self.signatures = sig
                changed_tables = []
                for t in suspects:
                    fp = self._fingerprint(*t)
                    if self.fingerprints.get(t) != fp:
                        if t in self.fingerprints:
                            changed_tables.append(t)
                        self.fingerprints[t] = fp
                if full:
                    self.last_full = now
                    try:
                        self.signatures = self._read_signatures()
                        self.fast_path = True
                    except db.DatabaseUnavailable:
                        raise
                    except Exception:
                        self.fast_path = False  # no permission on the system views: fingerprints only
                keys = sorted({k for t in changed_tables for k in self.tables[t]})
                first_load = not store.ready
                if first_load:
                    store.load()
                elif keys:
                    store.load(keys)
                if first_load or keys:
                    for hook in self.after_load:
                        try:
                            hook(keys, first_load)
                        except Exception:
                            pass  # a comfort feature must never break the synchronisation
                recovered = self.state != "live"
                self.state, self.error, self.last_check = "live", None, time.time()
                if keys and not first_load:
                    self.last_change = self.last_check
                    event = {"type": "data", "version": store.version, "datasets": keys, "pages": pages_for(keys),
                             "tables": [f"{d}.{t}" for d, t in changed_tables], "at": self.last_check}
                    self.changes = ([event] + self.changes)[:30]
                    self.broker.publish(event)
                elif recovered:
                    self.broker.publish({"type": "status", **self.status()})
                return keys
            except db.DatabaseUnavailable as exc:
                was = self.state
                self.state, self.error, self.last_check = "offline", str(exc)[:200], time.time()
                if was != "offline":
                    self.broker.publish({"type": "status", **self.status()})
                return []

    def status(self) -> dict:
        return {"state": self.state, "error": self.error, "version": store.version, "last_check": self.last_check,
                "last_change": self.last_change, "interval": settings.sync_interval, "tables_watched": len(self.tables),
                "method": "system views + fingerprint" if self.fast_path else "fingerprint", "clients": len(self.broker.clients)}

    # -- background thread --------------------------------------------------
    def _run(self):
        while not self._stop.is_set():
            self.check()
            self._stop.wait(settings.sync_interval if self.state == "live" else min(10.0, settings.sync_interval * 3))

    def start(self, loop):
        self.broker.loop = loop
        threading.Thread(target=self._run, name="sql-sync", daemon=True).start()

    def stop(self):
        self._stop.set()


watcher = Watcher()

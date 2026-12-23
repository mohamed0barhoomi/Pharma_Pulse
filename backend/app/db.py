"""SQL Server access.

Every query of the website and of Rafik runs as the read-only database user
(EXECUTE AS USER), with parameters only: no SQL text ever comes from a user or from the AI.
"""
import decimal
import threading
import time

import pandas as pd
import pyodbc

from .config import settings

pyodbc.pooling = False  # impersonated sessions must not be recycled by the driver pool
_local = threading.local()
_state = {"ok": False, "error": None, "last_ok": None}


class DatabaseUnavailable(RuntimeError):
    pass


def _connect(db: str, readonly: bool) -> pyodbc.Connection:
    cn = pyodbc.connect(
        f"DRIVER={{{settings.sql_driver}}};SERVER={settings.sql_server};DATABASE={db};"
        "Trusted_Connection=yes;APP=PharmaPlatform;", autocommit=True, timeout=5)
    cn.timeout = 60
    if readonly and settings.ro_user:
        cn.execute(f"EXECUTE AS USER = '{settings.ro_user}'")
    return cn


def _cursor(db: str, readonly: bool):
    conns = getattr(_local, "conns", None)
    if conns is None:
        conns = _local.conns = {}
    key = (db, readonly)
    if key not in conns:
        conns[key] = _connect(db, readonly)
    return conns[key].cursor()


def _drop(db: str, readonly: bool):
    cn = getattr(_local, "conns", {}).pop((db, readonly), None)
    if cn is not None:
        try:
            cn.close()
        except pyodbc.Error:
            pass


def query(db: str, sql: str, params: tuple = (), readonly: bool = True) -> pd.DataFrame:
    """Run one SELECT and return a DataFrame. Reconnects once if the connection was lost."""
    last = None
    for attempt in range(2):
        try:
            cur = _cursor(db, readonly)
            cur.execute(sql, params)
            cols = [c[0] for c in cur.description]
            rows = cur.fetchall()
            cur.close()
            _state.update(ok=True, error=None, last_ok=time.time())
            df = pd.DataFrame.from_records(rows, columns=cols)
            for c in df.columns:  # DECIMAL arrives as decimal.Decimal
                if df[c].dtype == object:
                    first = df[c].dropna()
                    if len(first) and isinstance(first.iloc[0], decimal.Decimal):
                        df[c] = df[c].astype(float)
            return df
        except pyodbc.Error as exc:
            last = exc
            _drop(db, readonly)
    _state.update(ok=False, error=str(last)[:300])
    raise DatabaseUnavailable(str(last)[:300])


def status() -> dict:
    return dict(_state)

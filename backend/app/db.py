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


def driver() -> str:
    """The ODBC driver to use: the one named in .env when it is installed, else the newest SQL Server driver on this PC."""
    installed = pyodbc.drivers()
    if settings.sql_driver in installed:
        return settings.sql_driver
    modern = sorted((d for d in installed if d.startswith("ODBC Driver") and d.endswith("for SQL Server")),
                    key=lambda d: int("".join(ch for ch in d if ch.isdigit()) or 0), reverse=True)
    if modern:
        return modern[0]
    raise DatabaseUnavailable("No SQL Server ODBC driver is installed on this PC. Install 'ODBC Driver 18 for SQL Server' (see the README).")


def connection_string(db: str) -> str:
    """Built only from the .env settings. The password, when one is used, never leaves this function (it is not logged)."""
    def esc(v: str) -> str:   # ODBC escaping, so a ; or } in a value cannot add a keyword
        return "{" + v.replace("}", "}}") + "}"
    name = driver()
    parts = [f"DRIVER={{{name}}}", f"SERVER={esc(settings.sql_server)}", f"DATABASE={esc(db)}", "APP=PharmaPlatform"]
    parts += [f"UID={esc(settings.sql_user)}", f"PWD={esc(settings.sql_password)}"] if settings.sql_user else ["Trusted_Connection=yes"]
    if "ODBC Driver 18" in name or "ODBC Driver 19" in name:   # these drivers encrypt by default and refuse a local self-signed certificate
        enc = settings.sql_encrypt if settings.sql_encrypt in ("yes", "no", "optional", "strict", "mandatory") else "optional"
        parts += [f"Encrypt={enc}", f"TrustServerCertificate={'yes' if settings.sql_trust_cert else 'no'}"]
    return ";".join(parts) + ";"


def _connect(db: str, readonly: bool) -> pyodbc.Connection:
    cn = pyodbc.connect(connection_string(db), autocommit=True, timeout=5)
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

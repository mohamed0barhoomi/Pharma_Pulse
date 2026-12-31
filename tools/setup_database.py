"""Creates the three PharmaPulse databases on YOUR SQL Server, from the scripts in database/sql and the data pack in database/data.

    python tools/setup_database.py            create the databases, load the data, add the relationships and the read-only user
    python tools/setup_database.py --check    change nothing: only say what exists and whether it matches the data pack
    python tools/setup_database.py --rebuild  delete the databases THIS TOOL created earlier, then create them again

The server, the login and the database names come from the .env file (SQL_SERVER, SQL_USER, DB_SALES, ...).
Safety: a database that already exists and was not created by this tool is never changed and never deleted.
"""
import datetime as dt
import decimal
import gzip
import json
import sys
import time
from pathlib import Path

import pyodbc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import db                      # noqa: E402
from app.config import settings         # noqa: E402

BASE = ROOT / "database"
MARK = "PharmaPulseSetup"    # extended property written on every database this tool creates
NAMES = {"sales": settings.db_sales, "payments": settings.db_payments, "staging": settings.db_staging}
INTS = {"int", "bigint", "smallint", "tinyint"}
DECIMALS = {"decimal", "numeric", "money", "smallmoney"}


def q(name: str) -> str:
    return "[" + name.replace("]", "]]") + "]"


def say(text: str = ""):
    print(text, flush=True)


def stop(text: str):
    say("\n  STOPPED: " + text)
    sys.exit(1)


def connect(database: str):
    try:
        return pyodbc.connect(db.connection_string(database), autocommit=True, timeout=10)
    except db.DatabaseUnavailable as exc:
        stop(str(exc))
    except pyodbc.Error as exc:
        first = str(exc.args[-1] if exc.args else exc)[:300]
        stop(f"cannot connect to SQL Server '{settings.sql_server}' (database {database}).\n  {first}\n"
             "  Check SQL_SERVER (and SQL_USER / SQL_PASSWORD if you do not use Windows authentication) in the .env file,\n"
             "  and that the SQL Server service is running. See the README, part 'If something goes wrong'.")


def batches(path: Path, database: str):
    """The statements of a script, split on GO. The USE line is replaced by the database name from .env."""
    out, cur = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip().upper() == "GO":
            out.append("\n".join(cur))
            cur = []
        elif not line.strip().upper().startswith("USE ["):
            cur.append(line)
    out.append("\n".join(cur))
    return [b for b in out if any(ln.strip() and not ln.strip().startswith("--") for ln in b.splitlines())]


def converter(type_name: str):
    if type_name in DECIMALS:
        return decimal.Decimal
    if type_name in ("datetime", "datetime2", "smalldatetime"):
        return dt.datetime.fromisoformat
    if type_name == "date":
        return dt.date.fromisoformat
    if type_name == "time":
        return dt.time.fromisoformat
    if type_name in ("varbinary", "binary", "image"):
        return bytes.fromhex
    return None


def load_table(cur, folder: Path, t: dict):
    full = f"{q(t['schema'])}.{q(t['table'])}"
    conv = [converter(c["type"]) for c in t["columns"]]
    cols = ", ".join(q(c["name"]) for c in t["columns"])
    sql = f"INSERT INTO {full} ({cols}) VALUES ({', '.join('?' * len(conv))})"
    if t["identity"]:
        cur.execute(f"SET IDENTITY_INSERT {full} ON")
    chunk = []

    def flush():
        if chunk:
            cur.executemany(sql, chunk)
            chunk.clear()
    with gzip.open(folder / f"{t['table']}.jsonl.gz", "rt", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            chunk.append([v if v is None or fn is None else fn(v) for v, fn in zip(row, conv)])
            if len(chunk) >= 2000:
                flush()
    flush()
    if t["identity"]:
        cur.execute(f"SET IDENTITY_INSERT {full} OFF")


def fingerprint(cur, t: dict):
    n, c = cur.execute(f"SELECT COUNT_BIG(*), CHECKSUM_AGG(BINARY_CHECKSUM(*)) FROM {q(t['schema'])}.{q(t['table'])}").fetchone()
    return int(n), None if c is None else int(c)


def readonly_user(cur):
    user = settings.ro_user
    if not user:
        return
    cur.execute(f"IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'{user}') CREATE USER {q(user)} WITHOUT LOGIN")
    cur.execute(f"ALTER ROLE db_datareader ADD MEMBER {q(user)}")
    cur.execute(f"DENY INSERT, UPDATE, DELETE, ALTER, EXECUTE TO {q(user)}")


def state(master, name: str) -> str:
    """'missing', 'ours' (created by this tool), 'empty' or 'foreign' (exists with tables, not created by this tool)."""
    if master.execute("SELECT DB_ID(?)", name).fetchval() is None:
        return "missing"
    cn = connect(name)
    cur = cn.cursor()
    ours = cur.execute("SELECT COUNT(*) FROM sys.extended_properties WHERE class = 0 AND name = ?", MARK).fetchval()
    tables = cur.execute("SELECT COUNT(*) FROM sys.tables WHERE is_ms_shipped = 0").fetchval()
    cn.close()
    return "ours" if ours else "empty" if not tables else "foreign"


def check(manifest) -> bool:
    master = connect("master").cursor()
    good = True
    for d in manifest["databases"]:
        name = NAMES[d["logical"]]
        st = state(master, name)
        if st == "missing":
            say(f"  {name}: does not exist yet")
            good = False
            continue
        cn = connect(name)
        cur = cn.cursor()
        bad = []
        for t in d["tables"]:
            try:
                if fingerprint(cur, t) != (t["rows"], t["checksum"]):
                    bad.append(t["table"])
            except pyodbc.Error:
                bad.append(t["table"] + " (missing)")
        cn.close()
        say(f"  {name}: {len(d['tables']) - len(bad)} of {len(d['tables'])} tables identical to the data pack" + (f" - different: {', '.join(bad)}" if bad else ""))
        good = good and not bad
    return good


def main():
    args = set(sys.argv[1:])
    if not (BASE / "manifest.json").exists():
        stop("database/manifest.json is missing. Clone the whole repository again.")
    manifest = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))
    say(f"\n  PharmaPulse database setup\n  Server: {settings.sql_server}   Login: {settings.sql_user or 'Windows authentication'}   Driver: {db.driver()}\n")
    if "--check" in args:
        ok = check(manifest)
        say("\n  Everything matches." if ok else "\n  Not ready: run this tool without --check (or with --rebuild).")
        sys.exit(0 if ok else 1)
    for d in manifest["databases"]:
        if not (BASE / "data" / d["logical"]).is_dir():
            stop(f"the data pack is missing (folder database/data/{d['logical']}). See the README, part 'Database', to get it.")

    master_cn = connect("master")
    master = master_cn.cursor()
    states = {d["logical"]: state(master, NAMES[d["logical"]]) for d in manifest["databases"]}
    foreign = [NAMES[k] for k, v in states.items() if v == "foreign"]
    if foreign:
        stop(f"{', '.join(foreign)} already exist(s) on this server and was not created by this tool, so nothing was changed.\n"
             "  If these are your working databases, you are already set up: start the platform.\n"
             "  Otherwise choose other names in .env (DB_SALES, DB_PAYMENTS, DB_STAGING) and run this tool again.")
    ours = [NAMES[k] for k, v in states.items() if v == "ours"]
    if ours and "--rebuild" not in args:
        say("  These databases were already created by this tool: " + ", ".join(ours))
        ok = check(manifest)
        say("\n  Nothing to do: the databases are ready." if ok else "\n  They are incomplete. Run:  python tools/setup_database.py --rebuild")
        sys.exit(0 if ok else 1)
    for name in ours:   # only reached with --rebuild, and only for databases carrying this tool's mark
        say(f"  Deleting {name} (created earlier by this tool)...")
        master.execute(f"ALTER DATABASE {q(name)} SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
        master.execute(f"DROP DATABASE {q(name)}")

    started = time.time()
    for n, d in enumerate(manifest["databases"], start=1):
        name = NAMES[d["logical"]]
        if master.execute("SELECT DB_ID(?)", name).fetchval() is None:
            master.execute(f"CREATE DATABASE {q(name)} COLLATE {d['collation']}")
        cn = connect(name)
        cur = cn.cursor()
        cur.execute("EXEC sys.sp_addextendedproperty @name = ?, @value = ?", MARK, "created by tools/setup_database.py")
        for b in batches(BASE / "sql" / f"{n}0_{d['default_name']}_tables.sql", name):
            cur.execute(b)
        say(f"  {name}: {len(d['tables'])} tables created, loading the data...")
        cur.fast_executemany = True
        bad = []
        for t in d["tables"]:
            load_table(cur, BASE / "data" / d["logical"], t)
            if fingerprint(cur, t) != (t["rows"], t["checksum"]):
                bad.append(t["table"])
        for b in batches(BASE / "sql" / f"{n}1_{d['default_name']}_relationships.sql", name):
            cur.execute(b)
        readonly_user(cur)
        rows = sum(t["rows"] for t in d["tables"])
        say(f"  {name}: {rows:,} rows loaded, relationships and read-only user added"
            + (f"\n     WARNING - not identical to the data pack: {', '.join(bad)}" if bad else " - identical to the data pack"))
        cn.close()
    master_cn.close()
    say(f"\n  Done in {time.time() - started:.0f} s. You can start the platform now (start.bat).")


if __name__ == "__main__":
    main()

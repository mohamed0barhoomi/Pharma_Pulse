"""Live-sync test with a real, fully reversible change.

It flips ONE flag (IsPayed) on ONE row of DW_Payment.dbo.DIM_TRANSACTION, the way a change coming from SSMS/SSIS would,
keeps it for a few seconds so the website can react, then puts the original value back and proves the table is identical
to before (row count + checksum). It uses your Windows login, not the website's read-only user (which cannot write).

Usage: python tools/sync_test.py [seconds to hold, default 20]
"""
import sys
import time

from pathlib import Path

import pyodbc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import db                      # noqa: E402  (connection settings come from .env)
from app.config import settings         # noqa: E402

HOLD = int(sys.argv[1]) if len(sys.argv) > 1 else 20
FP = "SELECT COUNT_BIG(*), CHECKSUM_AGG(BINARY_CHECKSUM(*)) FROM dbo.DIM_TRANSACTION"
cn = pyodbc.connect(db.connection_string(settings.db_payments), autocommit=True, timeout=60)
cur = cn.cursor()
before = tuple(cur.execute(FP).fetchone())
key, paid, a, b = cur.execute("SELECT TOP 1 TransactionKey, IsPayed, IsDestocked, IsRestocked FROM dbo.DIM_TRANSACTION WHERE IsPayed = 1 AND IsDestocked = 1 ORDER BY TransactionKey DESC").fetchone()
print(f"before   rows={before[0]} checksum={before[1]}  row TransactionKey={key} IsPayed={int(paid)}", flush=True)
try:
    n = cur.execute("UPDATE dbo.DIM_TRANSACTION SET IsPayed = 0 WHERE TransactionKey = ? AND IsPayed = 1", key).rowcount
    print(f"changed  {n} row: IsPayed 1 -> 0 at {time.strftime('%H:%M:%S')}; holding {HOLD} s", flush=True)
    time.sleep(HOLD)
finally:
    n = cur.execute("UPDATE dbo.DIM_TRANSACTION SET IsPayed = ? WHERE TransactionKey = ?", bool(paid), key).rowcount
    after = tuple(cur.execute(FP).fetchone())
    print(f"restored {n} row at {time.strftime('%H:%M:%S')}  rows={after[0]} checksum={after[1]}", flush=True)
    print("TABLE IDENTICAL TO BEFORE" if after == before else "!!! TABLE DIFFERS FROM BEFORE", flush=True)
    cn.close()
sys.exit(0 if after == before else 1)

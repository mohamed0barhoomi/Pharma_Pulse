"""Run the platform for testing with a separate data folder, so the owner's real password and chats are never touched.

A random test password is created on first run and saved in that test folder (test_password.txt).
Usage: python tools/preview.py [port]
"""
import os
import secrets
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
data = Path(os.environ.get("PHARMA_TEST_DIR") or Path(tempfile.gettempdir()) / "pharmapulse-test")
data.mkdir(parents=True, exist_ok=True)
os.environ["PHARMA_DATA_DIR"] = str(data)
os.chdir(ROOT / "backend")
sys.path.insert(0, str(ROOT / "backend"))

from app import auth  # noqa: E402

if "--fresh" not in sys.argv and not auth.is_set_up():
    pw = secrets.token_urlsafe(12)
    auth.set_password(pw)
    (data / "test_password.txt").write_text(pw, encoding="utf-8")

import uvicorn  # noqa: E402
from fastapi import Body  # noqa: E402

from app import main  # noqa: E402
from app.sync import watcher  # noqa: E402


@main.app.post("/api/_test/pretend-change", dependencies=[main.user])
def pretend_change(body: dict = Body(default={})):
    """TEST COPY ONLY (this route does not exist on the real site). Makes the watcher believe one table had another
    fingerprint a moment ago, so its next check reloads that table from SQL Server and tells the browsers, exactly as
    after a real change. Nothing is written to SQL Server: the same rows are read again."""
    table = str(body.get("table") or "payment")
    key = next((k for k in watcher.fingerprints if k[1] == table), None)
    if key is None:
        return {"ok": False, "tables": sorted(t for _, t in watcher.fingerprints)}
    watcher.fingerprints[key] = ("0", "0")
    return {"ok": True, "changed": watcher.check(force_full=True)}


port = next((int(a) for a in sys.argv[1:] if a.isdigit()), 8765)
uvicorn.run(main.app, host="127.0.0.1", port=port, log_level="info")

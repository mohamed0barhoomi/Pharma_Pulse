"""The connection is built only from .env settings: nothing tied to one PC, and no password when Windows authentication is used."""
from app import db
from app.config import settings


def test_windows_authentication_is_the_default(monkeypatch):
    monkeypatch.setattr(settings, "sql_user", "")
    monkeypatch.setattr(settings, "sql_server", r"MYPC\SQLEXPRESS")
    s = db.connection_string("AnyDatabase")
    assert "Trusted_Connection=yes" in s and "UID=" not in s and "PWD=" not in s
    assert r"SERVER={MYPC\SQLEXPRESS}" in s and "DATABASE={AnyDatabase}" in s


def test_sql_login_from_env_is_escaped(monkeypatch):
    monkeypatch.setattr(settings, "sql_user", "student")
    monkeypatch.setattr(settings, "sql_password", "a;b}c")
    s = db.connection_string("X")
    assert "UID={student}" in s and "PWD={a;b}}c}" in s and "Trusted_Connection" not in s


def test_driver_falls_back_to_an_installed_one(monkeypatch):
    monkeypatch.setattr(settings, "sql_driver", "A driver that is not installed")
    assert db.driver().startswith("ODBC Driver") and db.driver().endswith("for SQL Server")


def test_no_machine_specific_text_in_the_code():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    for f in [*root.glob("backend/app/**/*.py"), *root.glob("tools/*.py"), root / "start.bat", root / "setup_database.bat", root / ".env.example"]:
        text = f.read_text(encoding="utf-8", errors="ignore")
        assert "C:\\Users" not in text and "C:/Users" not in text and "OneDrive" not in text, f

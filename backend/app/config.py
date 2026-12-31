"""Settings read from the .env file at the project root. Nothing secret is hard-coded."""
import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


class Settings:
    sql_server = _env("SQL_SERVER", "localhost")
    sql_driver = _env("SQL_DRIVER")      # empty = the newest "ODBC Driver .. for SQL Server" installed on this PC
    sql_user = _env("SQL_USER")          # empty = Windows authentication (no password stored)
    sql_password = os.environ.get("SQL_PASSWORD", "")
    sql_encrypt = _env("SQL_ENCRYPT", "optional").lower()
    sql_trust_cert = _env("SQL_TRUST_SERVER_CERTIFICATE", "true").lower() != "false"
    db_sales = _env("DB_SALES", "DW_Sale_Vente")
    db_payments = _env("DB_PAYMENTS", "DW_Payment")
    db_staging = _env("DB_STAGING", "SA_DB_Pharma")
    ro_user = _env("SQL_READONLY_USER", "pharma_web_reader")
    sync_interval = float(_env("SYNC_INTERVAL_SECONDS", "2"))
    sync_full_check = float(_env("SYNC_FULL_CHECK_SECONDS", "20"))
    rafi9_model = _env("RAFI9_MODEL", "claude-haiku-5-5")
    ml_strict = _env("ML_STRICT_ENCODING", "false").lower() == "true"
    voice_stt_model = _env("VOICE_STT_MODEL", "base") if _env("VOICE_STT_MODEL", "base") in ("tiny", "base", "small", "medium") else "base"
    voice_tts_voice = _env("VOICE_TTS_VOICE", "brian").lower()
    data_dir = Path(_env("PHARMA_DATA_DIR") or ROOT / "backend" / "data")
    models_dir = ROOT / "backend" / "models"
    frontend_dist = ROOT / "frontend" / "dist"

    @property
    def api_key(self) -> str:
        # read at call time, so the key can be added to .env without restarting
        load_dotenv(ROOT / ".env", override=True)
        return _env("ANTHROPIC_API_KEY")


    @property
    def azure_speech(self) -> tuple[str, str]:
        """(key, region) of an Azure Speech resource, or ("", "") when none is set. Read at call time, like the Claude key."""
        load_dotenv(ROOT / ".env", override=True)
        key, region = _env("AZURE_SPEECH_KEY"), _env("AZURE_SPEECH_REGION").lower().replace(" ", "")
        return (key, region) if key and re.fullmatch(r"[a-z0-9]{3,40}", region) else ("", "")


settings = Settings()
for _name in (settings.db_sales, settings.db_payments, settings.db_staging, settings.ro_user):
    if _name and not re.fullmatch(r"[A-Za-z0-9_]+", _name):
        raise ValueError(f"Invalid database or user name in .env: {_name!r}")
settings.data_dir.mkdir(parents=True, exist_ok=True)

"""Single-user sign-in for the decision-maker.

The password is chosen on the first visit. Only a salted PBKDF2 hash is stored (backend/data/auth.json);
the session is a signed, HttpOnly, SameSite=Strict cookie. The server only listens on this PC (127.0.0.1).
"""
import hashlib
import hmac
import json
import secrets
import threading
import time

from fastapi import HTTPException, Request, Response

from .config import settings

COOKIE = "pp_session"
SESSION_HOURS = 12
ITERATIONS = 310_000
MIN_LENGTH = 8
_lock = threading.Lock()
_fails: list = []  # times of recent wrong passwords


def _file():
    return settings.data_dir / "auth.json"


def _read() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _hash(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS).hex()


def is_set_up() -> bool:
    return bool(_read().get("hash"))


def set_password(password: str):
    if len(password) < MIN_LENGTH:
        raise HTTPException(422, f"Password too short (minimum {MIN_LENGTH} characters)")
    salt = secrets.token_bytes(16)
    with _lock:
        data = {"salt": salt.hex(), "hash": _hash(password, salt), "secret": secrets.token_hex(32), "created": time.time()}
        _file().write_text(json.dumps(data), encoding="utf-8")


def check_password(password: str) -> bool:
    now = time.time()
    with _lock:
        _fails[:] = [t for t in _fails if now - t < 60]
        if len(_fails) >= 5:
            raise HTTPException(429, "Too many attempts. Wait one minute.")
    data = _read()
    ok = bool(data.get("hash")) and hmac.compare_digest(_hash(password, bytes.fromhex(data["salt"])), data["hash"])
    if not ok:
        with _lock:
            _fails.append(now)
    return ok


def _sign(payload: str, secret: str) -> str:
    return hmac.new(bytes.fromhex(secret), payload.encode(), hashlib.sha256).hexdigest()


def open_session(response: Response):
    secret = _read()["secret"]
    payload = f"{int(time.time()) + SESSION_HOURS * 3600}.{secrets.token_hex(8)}"
    response.set_cookie(COOKIE, f"{payload}.{_sign(payload, secret)}", max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", path="/")


def close_session(response: Response):
    response.delete_cookie(COOKIE, path="/")


def signed_in(request: Request) -> bool:
    token, secret = request.cookies.get(COOKIE, ""), _read().get("secret")
    if not secret or token.count(".") != 2:
        return False
    exp, nonce, sig = token.split(".")
    return hmac.compare_digest(sig, _sign(f"{exp}.{nonce}", secret)) and exp.isdigit() and int(exp) > time.time()


def require_user(request: Request):
    """Dependency of every data route."""
    if not signed_in(request):
        raise HTTPException(401, "Sign in required")
    # a state-changing request must come from the site itself (defence in depth on top of SameSite=Strict)
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and origin.split("://", 1)[-1] != request.headers.get("host"):
            raise HTTPException(403, "Cross-site request refused")

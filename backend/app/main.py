"""Pharma platform API: BI pages, ML predictions, live SQL Server sync, Rafik and the website itself."""
import asyncio
import json
import time
from contextlib import asynccontextmanager

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import auth, db, warm
from .bi import pages
from .bi.labels import ALL_LABELS
from .config import settings
from .ml import features, registry
from .rafi9 import agent
from .store import store
from .sync import watcher
from .voice import stt, tts


@asynccontextmanager
async def lifespan(app: FastAPI):
    if warm.after_load not in watcher.after_load:
        watcher.after_load.append(warm.after_load)  # pages and models are prepared in the background, before the first click
    watcher.start(asyncio.get_running_loop())
    yield
    watcher.stop()


app = FastAPI(title="Pharma platform", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=5)  # level 5: nearly the size of level 9, several times faster
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
user = Depends(auth.require_user)


@app.exception_handler(db.DatabaseUnavailable)
async def _db_down(request: Request, exc: db.DatabaseUnavailable):
    return JSONResponse({"detail": "SQL Server is not reachable", "code": "database_offline"}, status_code=503)


@app.exception_handler(registry.ModelError)
async def _model_error(request: Request, exc: registry.ModelError):
    return JSONResponse({"detail": exc.message, "fields": exc.fields, "code": "model_input"}, status_code=422)


@app.middleware("http")
async def _headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# ------------------------------------------------------------------ sign-in
@app.get("/api/auth/state")
def auth_state(request: Request):
    return {"setup_needed": not auth.is_set_up(), "signed_in": auth.signed_in(request), "min_length": auth.MIN_LENGTH}


@app.post("/api/auth/setup")
def auth_setup(response: Response, body: dict = Body(...)):
    if auth.is_set_up():
        raise HTTPException(409, "A password already exists")
    auth.set_password(str(body.get("password", "")))
    auth.open_session(response)
    return {"ok": True}


@app.post("/api/auth/login")
def auth_login(response: Response, body: dict = Body(...)):
    if not auth.check_password(str(body.get("password", ""))):
        raise HTTPException(401, "Wrong password")
    auth.open_session(response)
    return {"ok": True}


@app.post("/api/auth/logout")
def auth_logout(response: Response):
    auth.close_session(response)
    return {"ok": True}


# ------------------------------------------------------------------ BI
def _model():
    if watcher.state == "offline" and not store.ready:
        raise db.DatabaseUnavailable(watcher.error or "offline")
    return store.model()


def _page(page: str, filters: dict | None) -> dict:
    if page not in pages.PAGES:
        raise HTTPException(404, "Unknown page")
    return pages.build(page, filters, _model())


_slim = pages.slim


@app.get("/api/meta", dependencies=[user])
def meta():
    return {"pages": pages.PAGE_META, "labels": ALL_LABELS, "sync": watcher.status(), "rafi9": agent.status(),
            # names only, read from the registry: the model files themselves are not needed to draw the menu
            "models": [{"key": k, "page": registry.SPECS[k]["page"], "title": registry.SPECS[k]["title"]} for k in registry.available()]}


@app.post("/api/bi/{page}", dependencies=[user])
def bi_page(page: str, body: dict = Body(default={})):
    if page not in pages.PAGES:
        raise HTTPException(404, "Unknown page")
    # the page is written once per data version and filter set, then sent as it is
    return Response(pages.body(page, body.get("filters"), _model()), media_type="application/json")


@app.post("/api/bi/{page}/table", dependencies=[user])
def bi_table(page: str, body: dict = Body(...)):
    spec = _page(page, body.get("filters"))
    v = next((v for v in spec["visuals"] if v["id"] == body.get("visual") and v["type"] == "table"), None)
    if v is None:
        raise HTTPException(404, "Unknown table")
    rows = v["rows"]
    search = str(body.get("search") or "").strip().lower()
    if search:
        text_cols = [c["key"] for c in v["columns"] if c["fmt"] == "text"]
        rows = [r for r in rows if any(search in str(r.get(c) or "").lower() for c in text_cols)]
    sort = body.get("sort")
    if sort in {c["key"] for c in v["columns"]}:
        val = lambda r: r.get(sort)["en"] if isinstance(r.get(sort), dict) else r.get(sort)
        have = sorted((r for r in rows if val(r) is not None), key=val, reverse=body.get("dir") == "desc")
        rows = have + [r for r in rows if val(r) is None]
    offset, limit = max(0, int(body.get("offset") or 0)), min(200, max(1, int(body.get("limit") or 10)))
    return {"rows": rows[offset: offset + limit], "total": len(rows), "version": spec["version"]}


# ------------------------------------------------------------------ ML
@app.get("/api/ml/models", dependencies=[user])
def ml_models(page: str | None = None):
    return registry.catalogue(page)


def _key(key: str) -> str:
    if key not in registry.available():
        raise HTTPException(404, "Unknown model")
    return key


@app.post("/api/ml/{key}/records", dependencies=[user])
def ml_records(key: str, body: dict = Body(default={})):
    return features.records(_key(key), str(body.get("search") or ""), str(body.get("parent") or ""), min(100, int(body.get("limit") or 40)))


@app.post("/api/ml/{key}/features", dependencies=[user])
def ml_features(key: str, body: dict = Body(...)):
    return features.features(_key(key), str(body.get("record")))


@app.post("/api/ml/{key}/predict", dependencies=[user])
def ml_predict(key: str, body: dict = Body(...)):
    record = body.get("record")
    return pages.plain(features.run(_key(key), str(record) if record else None, body.get("values") or {}))


# ------------------------------------------------------------------ live sync
@app.get("/api/sync/status", dependencies=[user])
def sync_status():
    tables = [{"database": d, "table": t, "rows": (watcher.fingerprints.get((d, t)) or (None,))[0]} for d, t in sorted(watcher.tables)]
    return {**watcher.status(), "changes": watcher.changes, "tables": tables, "database": db.status(), "warm": warm.state}


@app.post("/api/sync/check", dependencies=[user])
def sync_check():
    changed = watcher.check(force_full=True)
    return {"changed": changed, **watcher.status()}


@app.get("/api/stream", dependencies=[user])
async def stream(request: Request):
    """Server-Sent Events: tells the browser which pages changed, the moment SQL Server changes."""
    q = watcher.broker.subscribe()

    async def events():
        try:
            yield f"data: {json.dumps({'type': 'status', **watcher.status()}, default=str)}\n\n"
            while True:
                try:
                    yield f"data: {await asyncio.wait_for(q.get(), timeout=15)}\n\n"
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield f"data: {json.dumps({'type': 'ping', 'state': watcher.state, 'version': store.version, 'last_check': watcher.last_check})}\n\n"
        finally:
            watcher.broker.unsubscribe(q)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


# ------------------------------------------------------------------ Rafik
@app.get("/api/rafi9/status", dependencies=[user])
def rafi9_status():
    return agent.status()


@app.post("/api/rafi9/history", dependencies=[user])
def rafi9_history(body: dict = Body(default={})):
    return agent.transcript(str(body.get("conversation") or ""))


@app.post("/api/rafi9/reset", dependencies=[user])
def rafi9_reset(body: dict = Body(default={})):
    agent.reset(str(body.get("conversation") or ""))
    return {"ok": True}


@app.post("/api/rafi9/chat", dependencies=[user])
async def rafi9_chat(body: dict = Body(...)):
    text = str(body.get("message") or "").strip()
    if not text or len(text) > 4000:
        raise HTTPException(422, "Message empty or too long")

    async def events():
        async for ev in agent.chat(str(body.get("conversation") or ""), text, body.get("context") or {}):
            yield f"data: {json.dumps(ev, default=str)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})


# ------------------------------------------------------------------ Rafik's voice
@app.get("/api/voice/status", dependencies=[user])
def voice_status(warm: bool = False):
    if warm:
        stt.warm()
    return {"stt": stt.status(), "tts": tts.status()}


@app.post("/api/voice/stt", dependencies=[user])
async def voice_stt(request: Request, prev: str = "", hint: str = ""):
    """Body: one spoken sentence as raw 16 kHz mono 16-bit PCM. The audio is recognised on this PC and not kept."""
    raw = await request.body()
    if len(raw) > stt.RATE * 2 * (stt.MAX_SECONDS + 2):
        raise HTTPException(413, "Audio too long")
    if not stt.installed():
        raise HTTPException(503, "Speech recognition is not installed")
    try:
        return await run_in_threadpool(stt.transcribe, stt.from_pcm16(raw), prev or None, hint or None)
    except Exception as exc:
        raise HTTPException(503, f"Speech recognition is not available: {type(exc).__name__}")


@app.post("/api/voice/tts", dependencies=[user])
async def voice_tts(body: dict = Body(...)):
    try:
        audio, info = await tts.synthesize(str(body.get("text") or ""), str(body.get("voice") or ""), str(body.get("tone") or "neutral"),
                                           float(body.get("speed") or 1), body.get("urgent") is True)
    except (ValueError, TypeError):
        raise HTTPException(422, "Nothing to say")
    except tts.Unavailable as exc:
        raise HTTPException(503, str(exc))
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store", "X-Voice": info["voice"],
                                                             "X-Voice-Ms": str(info["ms"]), "X-Voice-Cache": "1" if info["cache"] else "0",
                                                             "X-Voice-Provider": str(info.get("provider", ""))})


@app.get("/api/health")
def health():
    return {"ok": True, "time": time.time(), "ready": warm.state["ready"]}


# ------------------------------------------------------------------ website (built React app)
@app.get("/{path:path}", include_in_schema=False)
def site(path: str):
    if path.startswith("api/"):
        raise HTTPException(404)
    dist = settings.frontend_dist.resolve()
    target = (dist / path).resolve()
    if path and target.is_file() and target.is_relative_to(dist):
        headers = {"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else {}
        return FileResponse(target, headers=headers)
    if path.startswith("assets/"):
        raise HTTPException(404)  # a file of an older version of the site: say so, do not answer with the home page
    index = dist / "index.html"
    if not index.is_file():
        return JSONResponse({"detail": "The website is not built yet. Run start.bat."}, status_code=503)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})

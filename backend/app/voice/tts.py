"""Text to speech with a neural voice (Microsoft's online neural voices, reached with the edge-tts package).

One voice for everything Rafik says. The voices listed here speak French and English with the same timbre, so
Rafik stays the same person when the language changes. The service is free and has no key, but it can be slow
or refuse a request: every sentence has a deadline, a second attempt in parallel when the first is slow, and a
cache. When it still fails the browser is told, and falls back to the PC's own voice instead of staying silent.

Optional: with AZURE_SPEECH_KEY and AZURE_SPEECH_REGION in .env, the same voices are asked from Microsoft's official
Azure Speech service instead (one fast HTTPS request per sentence). If Azure refuses or fails, the free service is used.
"""
import asyncio
import hashlib
import logging
import re
import time

from ..config import settings

log = logging.getLogger("uvicorn.error")

VOICES = {
    "brian": {"name": "en-US-BrianMultilingualNeural", "label": "Brian", "gender": "male",
              "about": ("Calm, sincere man's voice", "Voix d'homme posée et sincère")},
    "andrew": {"name": "en-US-AndrewMultilingualNeural", "label": "Andrew", "gender": "male",
               "about": ("Warm, confident man's voice (the service is often slow for it)", "Voix d'homme chaleureuse et assurée (service souvent lent pour elle)")},
    "william": {"name": "en-AU-WilliamMultilingualNeural", "label": "William", "gender": "male",
                "about": ("Friendly man's voice", "Voix d'homme amicale")},
    "emma": {"name": "en-US-EmmaMultilingualNeural", "label": "Emma", "gender": "female",
             "about": ("Clear, conversational woman's voice", "Voix de femme claire et naturelle")},
    "ava": {"name": "en-US-AvaMultilingualNeural", "label": "Ava", "gender": "female",
            "about": ("Expressive, caring woman's voice", "Voix de femme expressive et attentionnée")},
}
# How the same voice changes with what is being said: (speaking rate in %, pitch in Hz). Small on purpose:
# the feeling comes from rhythm and intonation, not from effects.
TONES = {"neutral": (0, 0), "warm": (-3, 1), "serious": (-7, -3), "calm": (-8, -2), "upbeat": (4, 3)}
MAX_CHARS = 600
HEDGE_AFTER = 3.2      # seconds without sound before a second attempt starts beside the first
STALL = 2.5            # seconds without new sound, once it has begun, before another attempt starts
HEDGE_FIRST = 2.4      # same, for the first sentence of an answer: the wait before Rafik starts matters most
DEADLINE = 8.0        # seconds after which the sentence is given up
CACHE_FILES = 1500


class Unavailable(Exception):
    pass


# ------------------------------------------------------------------ Azure Speech (official, optional)
AZURE_TIMEOUT = 6.0
_azure = {"session": None, "off_until": 0.0, "problem": None}


class _Refused(Exception):
    """Azure answered, and said no (wrong key or region, quota used up). Asking again at once would not help."""
    def __init__(self, status: int, pause: float, why: str):
        super().__init__(why)
        self.status, self.pause, self.why = status, pause, why


def provider() -> str:
    return "azure" if settings.azure_speech[0] else "free"


def _ssml(text: str, voice: str, rate: str, pitch: str) -> str:
    from xml.sax.saxutils import escape
    said = escape(text)
    if (rate, pitch) != ("+0%", "+0Hz"):
        said = f"<prosody rate='{rate}' pitch='{pitch}'>{said}</prosody>"
    return f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'><voice name='{voice}'>{said}</voice></speak>"


async def _azure_once(text: str, voice: str, rate: str, pitch: str) -> bytes:
    import aiohttp
    key, region = settings.azure_speech
    if _azure["session"] is None or _azure["session"].closed:
        # one connection kept open between sentences: no new handshake each time
        _azure["session"] = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=AZURE_TIMEOUT, connect=3))
    headers = {"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
               "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3", "User-Agent": "voice-client"}
    async with _azure["session"].post(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
                                      data=_ssml(text, voice, rate, pitch).encode("utf-8"), headers=headers) as r:
        if r.status in (401, 403):
            raise _Refused(r.status, 600, "Azure Speech refused the key: check AZURE_SPEECH_KEY and AZURE_SPEECH_REGION in .env")
        if r.status == 429:
            raise _Refused(r.status, 60, "Azure Speech says the quota or the rate limit is reached")
        if r.status != 200:
            raise Unavailable(f"Azure Speech answered {r.status}")
        audio = await r.read()
    if len(audio) < 400:
        raise Unavailable("empty audio")
    return audio


async def _azure_say(text: str, voice: str, rate: str, pitch: str) -> bytes | None:
    """Audio from Azure, or None when the free service should be used for this sentence."""
    if time.time() < _azure["off_until"]:
        return None
    for attempt in (1, 2):
        try:
            audio = await _azure_once(text, voice, rate, pitch)
            _azure["problem"] = None
            return audio
        except _Refused as exc:
            _azure["off_until"], _azure["problem"] = time.time() + exc.pause, exc.why
            log.warning("%s. The free voice service is used for the next %d minutes.", exc.why, exc.pause // 60 or 1)
            return None
        except Exception as exc:      # network trouble, timeout: one more try, then the free service for this sentence
            if attempt == 2:
                _azure["problem"] = f"Azure Speech did not answer ({type(exc).__name__})"
                log.warning("Azure Speech did not answer (%s): the free voice service says this sentence", type(exc).__name__)
    return None


def _free() -> bool:
    try:
        import edge_tts  # noqa: F401
        return True
    except Exception:
        return False


def installed() -> bool:
    return _free() or provider() == "azure"


def default_voice() -> str:
    return settings.voice_tts_voice if settings.voice_tts_voice in VOICES else "brian"


def status() -> dict:
    return {"available": installed(), "default": default_voice(), "tones": list(TONES),
            "provider": provider(), "problem": _azure["problem"] if provider() == "azure" else None,
            "voices": [{"id": k, "label": v["label"], "gender": v["gender"], "about": {"en": v["about"][0], "fr": v["about"][1]}} for k, v in VOICES.items()]}


def clean(text: str) -> str:
    text = re.sub(r"[\x00-\x08\x0b-\x1f<>]", " ", str(text or ""))
    return re.sub(r"\s+", " ", text).strip()[:MAX_CHARS]


def prosody(tone: str, speed: float) -> tuple[str, str]:
    rate, pitch = TONES.get(tone, TONES["neutral"])
    rate += round((min(1.4, max(0.75, float(speed or 1))) - 1) * 100)
    return f"{rate:+d}%", f"{pitch:+d}Hz"


def _cache_file(voice: str, rate: str, pitch: str, text: str):
    d = settings.data_dir / "voice-cache"
    d.mkdir(parents=True, exist_ok=True)
    return d / (hashlib.sha256("|".join([voice, rate, pitch, text]).encode("utf-8")).hexdigest()[:32] + ".mp3")


def _trim_cache():
    files = sorted((settings.data_dir / "voice-cache").glob("*.mp3"), key=lambda f: f.stat().st_mtime)
    for f in files[: max(0, len(files) - CACHE_FILES)]:
        f.unlink(missing_ok=True)


async def _once(text: str, voice: str, rate: str, pitch: str, mark: list) -> bytes:
    import edge_tts
    out = bytearray()
    async for chunk in edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, connect_timeout=6, receive_timeout=10, max_retries=0).stream():
        if chunk["type"] == "audio":
            mark[0], mark[1] = time.time(), True      # sound is arriving
            out += chunk["data"]
    if len(out) < 400:
        raise Unavailable("empty audio")
    return bytes(out)


async def synthesize(text: str, voice_id: str | None = None, tone: str = "neutral", speed: float = 1.0, urgent: bool = False) -> tuple[bytes, dict]:
    """One sentence (or a few short ones) -> MP3 bytes. Raises Unavailable when the voice service gives nothing in time."""
    text = clean(text)
    if not text or not re.search(r"\w", text):
        raise ValueError("nothing to say")
    if not installed():
        raise Unavailable("edge-tts is not installed")
    voice_id = voice_id if voice_id in VOICES else default_voice()
    voice = VOICES[voice_id]["name"]
    rate, pitch = prosody(tone, speed)
    file = _cache_file(voice, rate, pitch, text)
    if file.exists():
        return file.read_bytes(), {"voice": voice_id, "cache": True, "ms": 0, "attempts": 0, "provider": "kept"}

    t0 = time.time()
    if provider() == "azure":
        audio = await _azure_say(text, voice, rate, pitch)
        if audio is not None:
            _keep(file, audio)
            return audio, {"voice": voice_id, "cache": False, "ms": int((time.time() - t0) * 1000), "attempts": 1, "provider": "azure"}
    if not _free():
        raise Unavailable("no voice service answered")
    mark = [t0, False]          # when something last happened (an attempt began, or sound arrived), and whether sound has arrived
    tasks = [asyncio.create_task(_once(text, voice, rate, pitch, mark))]
    attempts, audio = 1, None
    try:
        while tasks and audio is None:
            left = DEADLINE - (time.time() - t0)
            if left <= 0:
                break
            done, _ = await asyncio.wait(tasks, timeout=min(left, 0.3), return_when=asyncio.FIRST_COMPLETED)
            for d in done:
                tasks.remove(d)
                if d.exception() is None and audio is None:
                    audio = d.result()
            if audio is not None or attempts >= 3:
                continue
            # no answer yet, or the sound began and then stopped coming: try again beside the attempt that is still alive
            # a healthy service starts a short piece in about a second and a long one in two or three: waiting longer
            # than that means this request was lost
            patience = STALL if mark[1] else min(HEDGE_AFTER, 1.3 + len(text) / 40)
            if not tasks or time.time() - mark[0] >= patience:
                attempts += 1
                mark[0], mark[1] = time.time(), False
                tasks.append(asyncio.create_task(_once(text, voice, rate, pitch, mark)))
    finally:
        for t in tasks:
            t.cancel()
    if audio is None:
        log.warning("Neural voice gave no audio in %.1fs (%d attempts)", time.time() - t0, attempts)
        raise Unavailable("the voice service did not answer in time")
    _keep(file, audio)
    return audio, {"voice": voice_id, "cache": False, "ms": int((time.time() - t0) * 1000), "attempts": attempts, "provider": "free"}


def _keep(file, audio: bytes):
    try:
        file.write_bytes(audio)
        _trim_cache()
    except OSError:
        pass

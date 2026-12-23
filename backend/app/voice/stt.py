"""Speech to text on this PC (Whisper, through faster-whisper). The audio never leaves the computer.

One call = one sentence of the user: check that somebody spoke, detect French or English from the voice,
then write the words in that language.
"""
import logging
import math
import os
import re
import threading
import time

import numpy as np

from ..config import settings
from . import lang

log = logging.getLogger("uvicorn.error")
RATE = 16000
MAX_SECONDS = 30
_lock = threading.Lock()
_state: dict = {"model": None, "error": None, "loading": False}

# A few words of the trade, so the recogniser spells them the way the platform does.
GLOSSARY = {
    "fr": "Rafik, pharmacie, chiffre d'affaires hors taxes, TVA, fournisseurs, clients, marge, stock, ventes au comptoir, prévision.",
    "en": "Rafik, pharmacy, revenue excluding VAT, suppliers, customers, margin, stock, counter sales, forecast.",
}
# Sentences the model is known to invent on noise or silence.
INVENTED = re.compile(r"sous-titres|sous-titrage|amara\.org|merci d'avoir regard|thanks? for watching|thank you for watching|subtitles by|"
                      r"abonnez-vous|please subscribe", re.I)


def installed() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def status() -> dict:
    return {"available": installed() and _state["error"] is None, "model": settings.voice_stt_model,
            "ready": _state["model"] is not None, "loading": _state["loading"], "error": _state["error"]}


def model():
    if _state["model"] is None:
        with _lock:
            if _state["model"] is None:
                _state["loading"] = True
                try:
                    from faster_whisper import WhisperModel
                    t = time.time()
                    _state["model"] = WhisperModel(settings.voice_stt_model, device="cpu", compute_type="int8",
                                                   cpu_threads=max(2, min(8, os.cpu_count() or 4)))
                    _state["error"] = None
                    log.info("Speech recogniser '%s' ready in %.1fs", settings.voice_stt_model, time.time() - t)
                except Exception as exc:  # no internet for the first download, not enough memory...
                    _state["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
                    log.warning("Speech recogniser could not start: %s", _state["error"])
                    raise
                finally:
                    _state["loading"] = False
    return _state["model"]


def warm():
    """Loads the recogniser in the background so the first sentence is not slow."""
    if _state["model"] is None and not _state["loading"] and installed():
        threading.Thread(target=lambda: _quiet(model), daemon=True).start()


def _quiet(fn):
    try:
        fn()
    except Exception:
        pass


def _clean(text: str, language: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if INVENTED.search(text) or text.strip(" .").lower() in GLOSSARY[language].strip(" .").lower() and len(text) > 12:
        return ""
    return text


def _padded(audio):
    if len(audio) < RATE * 2:
        # a single word is recognised better with a little silence around it
        quiet = np.zeros(int(RATE * 0.4), dtype=np.float32)
        return np.concatenate([quiet, audio, quiet])
    return audio


def _write(m, audio, language: str) -> str:
    """The careful way: the full 30-second window of the recogniser, with its retries. About 1.5 s."""
    segments, _ = m.transcribe(_padded(audio), language=language, beam_size=5, condition_on_previous_text=False, without_timestamps=True,
                               vad_filter=False, initial_prompt=GLOSSARY[language])
    parts = [s.text.strip() for s in segments if not (s.no_speech_prob > 0.85 and s.avg_logprob < -1.2)]
    return _clean(" ".join(p for p in parts if p), language)


# The fast way. The recogniser normally listens to 30 seconds of sound, mostly silence, and it did so twice for every
# sentence (once to find the language, once to write the words). Here it listens once, to the sentence plus two seconds,
# and both the language and the words come from that single listen. Measured on this PC: about 0.45 s instead of 2.5 s.
PAD_SECONDS = 2.0      # silence kept after the sentence; with less, the last words are sometimes written twice
WEAK = -1.0            # average score under which the fast result is not trusted and the careful way is used
_REPEAT = re.compile(r"(.{5,}?[.?!…])\s*\1")
_STUTTER = re.compile(r"(\w+)(\W+\1)+\W*", re.I)      # one word written several times
_tokenizers: dict = {}


def _listen(m, audio):
    """One listen of the sentence -> (what the recogniser heard, P(French), P(English))."""
    feats = m.feature_extractor(_padded(audio))                       # 100 frames a second
    n = min(3000, int(math.ceil((feats.shape[1] + PAD_SECONDS * 100) / 2) * 2))
    feats = feats[:, :n] if feats.shape[1] >= n else np.pad(feats, ((0, 0), (0, n - feats.shape[1])))
    heard = m.encode(feats)
    p = {k.strip("<|>"): v for k, v in m.model.detect_language(heard)[0]}
    return heard, p


def _fast(m, heard, language: str):
    """Words from a listen already made -> (text, trusted)."""
    tk = _tokenizers.get(language)
    if tk is None:
        from faster_whisper.tokenizer import Tokenizer
        tk = _tokenizers[language] = Tokenizer(m.hf_tokenizer, True, task="transcribe", language=language)
    prompt = m.get_prompt(tk, tk.encode(" " + GLOSSARY[language].strip()), without_timestamps=True)
    r = m.model.generate(heard, [prompt], beam_size=5, return_scores=True, return_no_speech_prob=True, max_length=448)[0]
    score = r.scores[0] if r.scores else -9.0
    if r.no_speech_prob > 0.85 and score < -1.2:
        return "", True                                               # a noise, not words
    text = tk.decode([i for i in r.sequences_ids[0] if i < tk.eot])
    return _clean(text, language), score >= WEAK and not _REPEAT.search(text) and not _STUTTER.fullmatch(text.strip())


def transcribe(audio: np.ndarray, previous: str | None = None, hint: str | None = None) -> dict:
    """audio: mono float32 at 16 kHz. Returns text, language ("fr"/"en"), whether the language changed, and timings."""
    started = time.time()
    audio = np.ascontiguousarray(audio[: RATE * MAX_SECONDS], dtype=np.float32)
    empty = {"text": "", "language": previous if previous in lang.LANGS else None, "switched": False, "confidence": 0.0, "seconds": 0.0}
    if len(audio) < RATE * 0.25:
        return {**empty, "ms": 0}
    m = model()
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    spoken = get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=300, speech_pad_ms=100))
    seconds = sum(s["end"] - s["start"] for s in spoken) / RATE
    if seconds < 0.2:
        return {**empty, "ms": int((time.time() - started) * 1000)}
    with _lock:
        heard = None
        try:
            heard, p = _listen(m, audio)
        except Exception as exc:      # an internal detail of the recogniser changed: the careful way still works
            log.warning("Fast listening is not available (%s): using the careful way", f"{type(exc).__name__}: {str(exc)[:120]}")
            _, _, probs = m.detect_language(audio, vad_filter=True)
            p = dict(probs)

        def write(language: str) -> tuple[str, bool]:
            if heard is not None:
                try:
                    text, trusted = _fast(m, heard, language)
                    if trusted:
                        return text, True
                except Exception as exc:
                    log.warning("Fast writing failed (%s): using the careful way", f"{type(exc).__name__}: {str(exc)[:120]}")
            return _write(m, audio, language), False

        language, switched, confidence = lang.decide(p.get("fr", 0.0), p.get("en", 0.0), seconds, previous, hint)
        text, fast = write(language)
        if switched and not lang.enough_words_to_switch(text):
            # two words are not a reason to change the language of a conversation
            language, switched = previous, False
            text, fast = write(language)
    return {"text": text, "language": language, "switched": switched, "confidence": confidence, "seconds": round(seconds, 2),
            "heard": {"fr": round(p.get("fr", 0.0), 3), "en": round(p.get("en", 0.0), 3)}, "fast": fast, "ms": int((time.time() - started) * 1000)}


def from_pcm16(raw: bytes) -> np.ndarray:
    return np.frombuffer(raw[: len(raw) - len(raw) % 2], dtype="<i2").astype(np.float32) / 32768.0

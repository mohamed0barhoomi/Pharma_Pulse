"""Rafik's voice: language detection rules, tone of voice, and a real round trip (neural voice -> recogniser)."""
import asyncio
import io

import numpy as np
import pytest

from app.rafi9 import agent
from app.voice import lang, stt, tts


def test_language_follows_a_real_sentence_but_not_a_short_word():
    # first sentence of a conversation: what is heard wins
    assert lang.decide(0.02, 0.97, 2.5, None, "fr") == ("en", False, 0.98)
    # unclear first sentence: the interface language only breaks the tie
    assert lang.decide(0.30, 0.25, 1.0, None, "fr")[0] == "fr"
    # a full sentence in the other language: switch
    assert lang.decide(0.99, 0.005, 3.0, "en")[:2] == ("fr", True)
    assert lang.decide(0.004, 0.99, 2.0, "fr")[:2] == ("en", True)
    # one short word ("ok", "super", "stop") never switches, however sure the recogniser is
    assert lang.decide(0.99, 0.001, 0.5, "en")[:2] == ("en", False)
    # a short phrase must be very clear
    assert lang.decide(0.85, 0.15, 1.0, "en")[:2] == ("en", False)
    assert lang.decide(0.97, 0.02, 1.0, "en")[:2] == ("fr", True)
    # a longer sentence that is not clear enough keeps the language
    assert lang.decide(0.60, 0.40, 3.0, "en")[:2] == ("en", False)
    # other languages heard in noise are ignored: only French and English count
    assert lang.decide(0.0, 0.0, 2.0, "fr", "en")[:2] == ("fr", False)
    assert not lang.enough_words_to_switch("Super !") and lang.enough_words_to_switch("quel est le total")


def test_silence_and_noise_give_no_text():
    if not stt.installed():
        pytest.skip("faster-whisper is not installed")
    rng = np.random.default_rng(7)
    for audio in (np.zeros(32000, np.float32), rng.normal(0, 0.02, 32000).astype(np.float32), np.zeros(1000, np.float32)):
        r = stt.transcribe(audio, "fr", "en")
        assert r["text"] == "" and r["language"] == "fr" and r["switched"] is False


def test_tone_marker_is_taken_off_the_spoken_answer_and_nothing_else():
    def run(parts):
        t, out, tone = agent._Tone(), "", None
        for d in parts:
            o, f = t.feed(d)
            out, tone = out + o, tone or f
        return out + t.flush(), tone
    assert run(["[ser", "ious]", " One customer", " is late."]) == ("One customer is late.", "serious")
    assert run(["[warm]\n", "Bonjour !"]) == ("Bonjour !", "warm")
    assert run(["Revenue [HT] is up."]) == ("Revenue [HT] is up.", None)
    assert run(["[Particulier] is first."]) == ("[Particulier] is first.", None)


def test_the_model_is_told_the_spoken_language_only_in_a_voice_conversation():
    voice = agent._context_text(agent._clean_context({"page": "sales", "lang": "en", "voice": True, "spoken": "fr"}))
    assert "detected from their voice): French" in voice and "interface language: English" in voice
    typed = agent._context_text(agent._clean_context({"page": "sales", "lang": "en", "spoken": "fr"}))
    assert "detected from their voice" not in typed
    assert agent._clean_context({"voice": True, "spoken": "de"})["spoken"] is None


def test_voice_settings_stay_in_safe_ranges():
    assert tts.prosody("serious", 1.0) == ("-7%", "-3Hz") and tts.prosody("upbeat", 1.0) == ("+4%", "+3Hz")
    assert tts.prosody("anything", 9) == ("+40%", "+0Hz") and tts.prosody("neutral", 0.1) == ("-25%", "+0Hz")
    assert tts.clean("  Hello <b>there</b>\n\n " + "x" * 2000).startswith("Hello b there /b") and len(tts.clean("x" * 2000)) == tts.MAX_CHARS
    assert tts.default_voice() in tts.VOICES


def test_voice_routes_need_a_sign_in_and_refuse_bad_input(client):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app, base_url="http://localhost") as anon:
        assert anon.get("/api/voice/status").status_code == 401
        assert anon.post("/api/voice/tts", json={"text": "hello"}).status_code == 401
        assert anon.post("/api/voice/stt", content=b"\0" * 100).status_code == 401
    s = client.get("/api/voice/status").json()
    assert {"stt", "tts"} <= set(s) and [v["id"] for v in s["tts"]["voices"]][0] == "brian"
    assert client.post("/api/voice/tts", json={"text": "   "}).status_code == 422
    assert client.post("/api/voice/stt", content=b"\0" * (stt.RATE * 2 * 40)).status_code == 413
    if stt.installed():
        r = client.post("/api/voice/stt?prev=en&hint=fr", content=b"\0" * 32000).json()
        assert r["text"] == "" and r["language"] == "en"


def _pcm(mp3: bytes) -> np.ndarray:
    import av
    out = []
    with av.open(io.BytesIO(mp3)) as c:
        rs = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in c.decode(audio=0):
            out += [f.to_ndarray().reshape(-1) for f in rs.resample(frame)]
        out += [f.to_ndarray().reshape(-1) for f in rs.resample(None)]
    return np.concatenate(out).astype(np.float32) / 32768.0


def test_real_voices_a_conversation_that_changes_language():
    """The neural voice says each line, the recogniser hears it: the language must follow full sentences only."""
    if not (stt.installed() and tts.installed()):
        pytest.skip("voice engines are not installed")
    lines = [("Good morning Rafik, what is the total revenue this month?", "en", False),
             ("Et maintenant, dis-moi quel fournisseur attend un paiement cette semaine.", "fr", True),
             ("Super.", "fr", False),
             ("Stop.", "fr", False),
             ("Thanks. Which customers have not paid their invoices yet?", "en", True)]

    async def speak():
        return [await tts.synthesize(text, "brian") for text, _, _ in lines]
    try:
        spoken = asyncio.run(speak())
    except tts.Unavailable:
        pytest.skip("the online voice service is not reachable right now")
    previous, peaks = None, []
    for (text, want, switch), (mp3, info) in zip(lines, spoken):
        audio = _pcm(mp3)
        peaks.append(float(np.abs(audio).max()))
        r = stt.transcribe(audio, previous, "en")
        assert (r["language"], r["switched"]) == (want, switch), (text, r)
        previous = r["language"]
    assert "revenue" in stt.transcribe(_pcm(spoken[0][0]), None, "fr")["text"].lower()
    assert max(peaks) < 0.99 and min(peaks) > 0.05      # no clipping, no silent file
    assert tts.synthesize and asyncio.run(tts.synthesize(lines[0][0], "brian"))[1]["cache"] is True   # said twice = instant


def test_azure_speech_is_used_when_a_key_is_set_and_the_free_service_when_azure_says_no(monkeypatch, tmp_path):
    from app.config import Settings
    monkeypatch.setattr(Settings, "azure_speech", property(lambda self: ("test-key", "westeurope")))
    monkeypatch.setattr(tts.settings, "data_dir", tmp_path, raising=False)
    monkeypatch.setitem(tts._azure, "off_until", 0.0)
    asked = []

    async def azure_ok(text, voice, rate, pitch):
        asked.append(("azure", text, voice, rate, pitch))
        return b"A" * 1000

    async def free(text, voice, rate, pitch, mark):
        asked.append(("free", text))
        return b"F" * 1000

    monkeypatch.setattr(tts, "_azure_once", azure_ok)
    monkeypatch.setattr(tts, "_once", free)
    assert tts.provider() == "azure" and tts.status()["provider"] == "azure"
    audio, info = asyncio.run(tts.synthesize("Bonjour, voici les chiffres.", "brian", "serious"))
    assert audio == b"A" * 1000 and info["provider"] == "azure" and asked == [("azure", "Bonjour, voici les chiffres.", "en-US-BrianMultilingualNeural", "-7%", "-3Hz")]
    audio, info = asyncio.run(tts.synthesize("Bonjour, voici les chiffres.", "brian", "serious"))
    assert info["cache"] and len(asked) == 1                      # the same sentence is not asked twice

    async def azure_no(text, voice, rate, pitch):
        raise tts._Refused(401, 600, "Azure Speech refused the key")

    monkeypatch.setattr(tts, "_azure_once", azure_no)
    audio, info = asyncio.run(tts.synthesize("A second sentence.", "brian"))
    assert audio == b"F" * 1000 and info["provider"] == "free" and tts.status()["problem"]
    asked.clear()
    asyncio.run(tts.synthesize("A third sentence.", "brian"))
    assert asked == [("free", "A third sentence.")]               # after a refusal Azure is left alone for a while

    # what is sent to Azure: the text is escaped, and no prosody tag when the tone is neutral
    assert "&amp;" in tts._ssml("Sales & stock", "v", "+0%", "+0Hz") and "<prosody" not in tts._ssml("x", "v", "+0%", "+0Hz")
    assert "<prosody rate='-7%' pitch='-3Hz'>" in tts._ssml("x", "v", "-7%", "-3Hz")


def test_without_an_azure_key_nothing_changes(monkeypatch):
    from app.config import Settings
    monkeypatch.setattr(Settings, "azure_speech", property(lambda self: ("", "")))
    assert tts.provider() == "free" and tts.status()["provider"] == "free" and tts.status()["problem"] is None

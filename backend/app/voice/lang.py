"""Which language is the user speaking: French or English.

The recogniser gives a probability for every language it knows, from the sound of the voice. Only French and
English count here. The rule below decides when the conversation follows a change, so that one short or unclear
word ("ok", "stop", "super", a name) never flips the language.
"""
LANGS = ("fr", "en")

FIRST_MIN = 0.60        # first sentence of a conversation: what is heard wins when it is at least this clear
SWITCH_LONG = 0.80      # a real sentence (1.5 s of speech or more) in the other language
SWITCH_SHORT = 0.93     # a short phrase (0.8 to 1.5 s) must be very clear
LONG_SECONDS, SHORT_SECONDS = 1.5, 0.8
MIN_WORDS_TO_SWITCH = 3


def decide(p_fr: float, p_en: float, seconds: float, previous: str | None = None, hint: str | None = None) -> tuple[str, bool, float]:
    """Returns (language, switched, confidence). `previous` is the conversation's language so far,
    `hint` only breaks a tie on the very first sentence."""
    previous = previous if previous in LANGS else None
    hint = hint if hint in LANGS else None
    total = max(p_fr, 0.0) + max(p_en, 0.0)
    if total < 1e-6:
        return previous or hint or "en", False, 0.0
    share = {"fr": max(p_fr, 0.0) / total, "en": max(p_en, 0.0) / total}
    heard = "fr" if share["fr"] >= share["en"] else "en"
    confidence = round(share[heard], 3)
    if previous is None:
        if confidence >= FIRST_MIN or hint is None:
            return heard, False, confidence
        return hint, False, confidence
    if heard == previous:
        return previous, False, confidence
    need = SWITCH_LONG if seconds >= LONG_SECONDS else SWITCH_SHORT if seconds >= SHORT_SECONDS else 2.0
    if confidence >= need:
        return heard, True, confidence
    return previous, False, confidence


def enough_words_to_switch(text: str) -> bool:
    return len(text.split()) >= MIN_WORDS_TO_SWITCH

"""
Personal Assistant — Translation helpers

brain.py routes messages through here so the local model gets English (small
models are much weaker in Tamil), and translates the reply back when the user
wrote in Tamil script.

Two kinds of Tamil input are recognised, and they are handled differently
because only one of them can actually be machine-translated:

  • Tamil script — "வணக்கம், எப்படி இருக்கிறீர்கள்?"
      Translated to English on the way in, and the reply is translated back to
      Tamil script on the way out. This round-trip works well.

  • Tanglish — Tamil typed in the Latin alphabet, "vanakkam, epdi iruka?"
      Passed through to the model untouched. Google Translate returns romanised
      Tamil unchanged no matter what source language you claim, and running it
      through indic-transliteration first mangles it badly ("vanakkam, epdi
      iruka?" comes back as "Can't wait to see you?") because informal Tanglish
      spelling doesn't follow ITRANS conventions, and embedded English words
      ("help", "tired") get destroyed. Llama handles Tanglish directly far
      better than either of those paths, so brain.py just asks it to reply in
      kind. detect() reports Tanglish so brain.py can add that instruction.

Everything degrades gracefully: if deep-translator isn't installed or the
machine is offline, the original text is returned untouched rather than
raising, so the assistant keeps working in English-only mode.
"""

import re
from functools import lru_cache

ENGLISH = "english"
TANGLISH = "tanglish"
TAMIL = "tamil"

# Tamil Unicode block.
_TAMIL_SCRIPT = re.compile(r"[஀-௿]")

# Unambiguous romanised Tamil words — one of these is enough to call it Tanglish.
_TANGLISH_STRONG = {
    "vanakkam", "nandri", "eppadi", "epdi", "epadi", "irukka", "iruka", "irukku",
    "irukken", "irukkeenga", "theriyuma", "theriyum", "puriyala", "puriyudha",
    "pannunga", "panren", "panra", "pannu", "sollunga", "solren", "seiyanum",
    "venum", "vendam", "romba", "konjam", "kandippa", "seri", "sari",
    "machan", "macha", "thambi", "anna", "akka", "amma", "appa",
    "saapdu", "saaptiya", "vanthutu", "poitu", "varen", "poren", "kekkanum",
    "onnum", "ellam", "yaaru", "eppo", "enge", "enga", "ennaachu",
    "illai", "illa", "aama", "aamaa", "nalla", "vaanga", "vaa", "innaiku",
}

# Weaker markers — common but short/ambiguous, so two are required to trigger.
_TANGLISH_WEAK = {
    "naan", "naa", "nee", "neenga", "avan", "aval", "avanga", "adhu", "athu",
    "idhu", "ithu", "unga", "ungal", "enna", "yenna", "ennoda", "enakku",
    "unakku", "da", "di", "la", "ah", "nu", "dhan", "than", "thaan",
}

_WORD = re.compile(r"[a-z]+")


def detect(text: str) -> str:
    """Returns ENGLISH, TANGLISH, or TAMIL."""
    if not text or not text.strip():
        return ENGLISH

    if _TAMIL_SCRIPT.search(text):
        return TAMIL

    words = set(_WORD.findall(text.lower()))
    if words & _TANGLISH_STRONG or len(words & _TANGLISH_WEAK) >= 2:
        return TANGLISH
    return ENGLISH


def is_tamil_input(text: str) -> bool:
    """True only for Tamil *script* — i.e. when the reply should be translated
    back to Tamil. Tanglish deliberately returns False; see the module docstring."""
    return detect(text) == TAMIL


def is_tanglish_input(text: str) -> bool:
    """True when the user typed Tamil using the Latin alphabet."""
    return detect(text) == TANGLISH


def to_english(text: str) -> str:
    """Tamil script -> English. Anything else is returned unchanged."""
    if detect(text) != TAMIL:
        return text
    return _translate(text, source="ta", target="en")


def to_tamil(text: str) -> str:
    """English -> Tamil script. Returns text unchanged on failure."""
    return _translate(text, source="en", target="ta")


# ── Internals ──────────────────────────────────────────────────────────────────

# Google's endpoint rejects very long single requests; chunk well under the limit.
_MAX_CHUNK = 4000


@lru_cache(maxsize=256)
def _translate(text: str, source: str, target: str) -> str:
    if not text or not text.strip():
        return text

    try:
        from deep_translator import GoogleTranslator
    except ImportError:
        # deep-translator not installed — stay in English-only mode.
        return text

    try:
        translator = GoogleTranslator(source=source, target=target)
        parts = [translator.translate(chunk) or "" for chunk in _chunks(text)]
        result = " ".join(p.strip() for p in parts if p.strip())
        return result or text
    except Exception:
        # Offline, rate-limited, or the service changed — never break the reply.
        return text


def _chunks(text: str):
    """Splits long text on sentence boundaries so nothing exceeds _MAX_CHUNK."""
    if len(text) <= _MAX_CHUNK:
        yield text
        return

    buffer = ""
    for piece in re.split(r"(?<=[.!?\n])\s+", text):
        if len(buffer) + len(piece) + 1 > _MAX_CHUNK and buffer:
            yield buffer
            buffer = ""
        buffer += piece + " "
    if buffer.strip():
        yield buffer


if __name__ == "__main__":
    import sys

    # The Windows console defaults to cp1252, which can't encode Tamil.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    samples = [
        "vanakkam, epdi iruka?",
        "வணக்கம், எப்படி இருக்கிறீர்கள்?",
        "open spotify please",
        "what is the weather like today",
    ]
    for s in samples:
        print(f"{s!r}\n  detect={detect(s)}  english={to_english(s)!r}\n")

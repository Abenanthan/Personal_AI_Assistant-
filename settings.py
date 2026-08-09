"""
Personal Assistant — User settings

Everything the user can change from the UI lives here: which brain to use, the
Gemini key, the two voices, and which personality is active. Backed by a plain
JSON file next to the app so it survives restarts and can be hand-edited.

config.py holds the defaults; this module overlays the user's choices on top.
Read through get(), write through set() — set() saves immediately, so a crash
never loses a setting the user just changed.

The Gemini key is stored in plain text in settings.json. That's the same trust
level as the rest of the app (reminders, profile facts) and it's a personal
machine, but it's worth knowing: don't commit settings.json. It's gitignored.
An environment variable, if present, wins over the stored value — that's the
better place for the key if you'd rather not have it on disk at all.
"""

import json
import os
import threading

import config

_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), config.SETTINGS_FILE
)

_DEFAULTS = {
    "backend": config.DEFAULT_BACKEND,
    "gemini_api_key": "",
    "gemini_model": config.GEMINI_MODEL,
    "ollama_model": config.OLLAMA_MODEL,
    "voice_tamil": config.VOICE_TAMIL,
    "voice_english": config.VOICE_ENGLISH,
    "voice_rate": config.VOICE_RATE,
    "speak_replies": config.SPEAK_REPLIES,
    "persona": config.DEFAULT_PERSONA,
    "persona_custom": "",
    "user_name": "",
}

_lock = threading.Lock()
_cache = None


def _load():
    global _cache
    if _cache is not None:
        return _cache
    data = dict(_DEFAULTS)
    try:
        with open(_PATH, "r", encoding="utf-8") as f:
            stored = json.load(f)
        # Overlay rather than replace, so a settings.json written by an older
        # version doesn't lose keys added since.
        data.update({k: v for k, v in stored.items() if k in _DEFAULTS})
    except (OSError, ValueError):
        pass
    _cache = data
    return _cache


def get(key: str):
    return _load().get(key, _DEFAULTS.get(key))


def set(key: str, value):  # noqa: A001 — reads naturally as settings.set(...)
    with _lock:
        data = _load()
        data[key] = value
        _save(data)


def update(**pairs):
    """Sets several keys with a single write."""
    with _lock:
        data = _load()
        data.update(pairs)
        _save(data)


def _save(data: dict):
    try:
        # Write to a temp file and replace, so an interrupted save can't leave
        # a truncated settings.json that fails to parse on next start.
        temp = _PATH + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(temp, _PATH)
    except OSError:
        pass


# ── Derived helpers ────────────────────────────────────────────────────────────


def gemini_key() -> str:
    """The key to use, environment first.

    An env var beats settings.json so you can keep the key off disk entirely if
    you prefer — set GEMINI_API_KEY and leave the UI field blank.
    """
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GENAI_API_KEY"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return (get("gemini_api_key") or "").strip()


def voice_for(language: str) -> str:
    from translate_utils import TAMIL

    return get("voice_tamil") if language == TAMIL else get("voice_english")


def persona_text() -> str:
    """The active personality's style text, with {name} / {user} filled in."""
    key = get("persona")
    if key == "custom":
        text = (get("persona_custom") or "").strip()
        if not text:
            # Empty custom persona would leave the assistant with no style at
            # all, which reads as a flat corporate bot. Fall back rather than
            # ship that.
            text = config.PERSONAS[config.DEFAULT_PERSONA]["text"]
    else:
        text = config.PERSONAS.get(key, config.PERSONAS[config.DEFAULT_PERSONA])["text"]

    name = (get("user_name") or "").strip()
    user = name or "them"
    possessive = f"{name}'s" if name else "their"
    return (
        text.replace("{name}", config.ASSISTANT_NAME)
        .replace("{user_possessive}", possessive)
        .replace("{user}", user)
    )


def reload():
    """Drops the cache so the next read re-reads the file from disk."""
    global _cache
    with _lock:
        _cache = None


if __name__ == "__main__":
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    print(f"settings file: {_PATH}")
    for name in sorted(_DEFAULTS):
        value = get(name)
        if name == "gemini_api_key" and value:
            value = f"<set, {len(value)} chars>"
        print(f"  {name:16} = {value!r}")
    print(f"\ngemini key resolved: {'yes' if gemini_key() else 'NO — will use Ollama'}")
    print(f"\npersona text:\n{persona_text()}")

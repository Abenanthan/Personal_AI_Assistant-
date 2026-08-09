"""
Personal Assistant — Brain backends

One function, chat(), that talks to either Google Gemini or a local Ollama
model and returns plain text. brain.py doesn't know or care which answered.

Why two:
    Gemini's free tier is dramatically better at Tamil and Tanglish than
    anything that fits in 4GB of VRAM, and it's faster. But it needs internet,
    a key, and quota — three things that can each vanish without warning.
    Ollama needs none of them.

So Gemini is tried first and Ollama catches every failure: no key, offline,
rate-limited, service error. The assistant degrades in quality rather than
falling over, and last_backend() tells the UI which one actually answered so
the user isn't left wondering why Tamil suddenly got worse.

Note on thinking: gemini-2.5-flash reasons before answering by default, which
adds seconds of latency and can consume the whole output budget on a short
reply, returning empty text. This is a casual chat assistant, so thinking is
switched off — see _GEMINI_THINKING_BUDGET.
"""

import threading

import settings

# Roles: the two APIs disagree on what to call the assistant.
_OLLAMA_ASSISTANT = "assistant"
_GEMINI_ASSISTANT = "model"

# 0 disables Gemini's pre-answer reasoning. Worth revisiting if the assistant
# ever needs to do real multi-step work, but for conversation it's pure latency.
_GEMINI_THINKING_BUDGET = 0

# Generous on purpose. On models that REJECT thinking_budget (gemini-3.6-flash),
# reasoning stays switched on and is billed against this same budget — with 400
# it consumed the lot, truncating Tamil replies mid-sentence and returning empty
# text often enough to bounce Tanglish to the local model. The persona caps reply
# length anyway, so headroom here costs nothing and unused tokens aren't charged.
# Tamil also runs 2-3x more tokens per sentence than English.
_MAX_OUTPUT_TOKENS = 2048
_TEMPERATURE = 0.85  # a friend should not sound deterministic

_lock = threading.Lock()
_last_backend = None
_last_error = None


def last_backend():
    """'gemini' | 'ollama' | None — whichever answered most recently."""
    return _last_backend


def last_error():
    """Why Gemini was skipped last time, if it was. None when all is well."""
    return _last_error


def available_backend() -> str:
    """What chat() would try first right now, without calling anything."""
    if settings.get("backend") == "gemini" and settings.gemini_key():
        return "gemini"
    return "ollama"


def chat(messages, system_prompt: str) -> str:
    """messages is [{'role': 'user'|'assistant', 'content': str}] — no system turn.

    Returns the reply text. Raises only if BOTH backends fail, since at that
    point there's genuinely nothing to say.
    """
    global _last_backend, _last_error

    if settings.get("backend") == "gemini":
        key = settings.gemini_key()
        if not key:
            _set_state(None, "No Gemini API key set — using the local model.")
        else:
            try:
                reply = _gemini(messages, system_prompt, key)
                _set_state("gemini", None)
                return reply
            except Exception as e:
                _set_state(None, _explain(e))

    reply = _ollama(messages, system_prompt)
    _set_state("ollama", _last_error)
    return reply


def _set_state(backend, error):
    global _last_backend, _last_error
    with _lock:
        if backend is not None:
            _last_backend = backend
        _last_error = error


def _explain(error: Exception) -> str:
    """A short reason for the UI badge.

    The unknown case includes Google's own message rather than just the
    exception class name. A bare "Gemini failed (ClientError)" is what made a
    retired-model 404 look like a broken API key — the actual text said exactly
    what was wrong.
    """
    text = str(error).lower()
    if _is_quota(error):
        # Every model in the chain is spent. The free tier is 20 requests per
        # day per model, so say so — otherwise this reads as a broken key.
        return (
            "Gemini free quota used up on every model (20/day each) — "
            "using the local model. Resets tomorrow."
        )
    if "api key" in text or "api_key" in text or "401" in text or "403" in text \
            or "permission" in text or "unauthenticated" in text:
        return "Gemini rejected the API key — using the local model."
    if _is_missing_model(error):
        return (
            f"Gemini model '{settings.get('gemini_model')}' isn't available to "
            "this key — using the local model."
        )
    if "deadline" in text or "timeout" in text or "connect" in text or "network" in text:
        return "Can't reach Gemini right now — using the local model."
    return f"Gemini error: {_api_message(error)} — using the local model."


def _api_message(error: Exception) -> str:
    """Google's human-readable message, if there is one."""
    detail = getattr(error, "message", None)
    if isinstance(detail, str) and detail.strip():
        return detail.strip()[:160]
    return f"{type(error).__name__}: {str(error)[:160]}"


# ── Gemini ─────────────────────────────────────────────────────────────────────

_client = None
_client_key = None

# Models that returned 429 (daily quota gone) or 404 (retired) this session.
# In-memory only: the free-tier counter resets daily, so a fresh launch
# tomorrow should try everything again.
_exhausted = set()


def _get_client(key: str):
    """One client per key. Rebuilt when the user pastes a different key."""
    global _client, _client_key
    with _lock:
        if _client is None or _client_key != key:
            from google import genai

            _client = genai.Client(api_key=key)
            _client_key = key
        return _client


def _gemini(messages, system_prompt: str, key: str) -> str:
    from google.genai import types

    client = _get_client(key)

    contents = [
        types.Content(
            role=_GEMINI_ASSISTANT if m["role"] == _OLLAMA_ASSISTANT else "user",
            parts=[types.Part(text=m["content"])],
        )
        for m in messages
    ]

    import config

    preferred = settings.get("gemini_model")
    order = [preferred] + [
        m for m in config.GEMINI_FALLBACK_MODELS if m != preferred
    ]

    failure = None
    for model in order:
        if model in _exhausted:
            continue
        try:
            return _generate(client, types, model, contents, system_prompt)
        except Exception as e:
            failure = e
            if _is_quota(e):
                # Free-tier quota is per DAY per MODEL (20 requests for
                # gemini-3.6-flash), so a sibling model has its own untouched
                # bucket. Remembered for this session only — not persisted,
                # because the daily counter resets and the preferred model
                # should get first refusal again tomorrow.
                _exhausted.add(model)
                continue
            if _is_missing_model(e):
                # Retired for good. Google still lists such models in
                # models.list() while generateContent 404s them, so persist the
                # move away rather than rediscovering this every launch.
                _exhausted.add(model)
                if model == preferred:
                    _promote_next(order, model)
                continue
            raise

    raise failure if failure else RuntimeError("No Gemini model available")


def _promote_next(order, dead_model: str):
    """Saves the first still-usable model as the new preferred one."""
    for candidate in order:
        if candidate != dead_model and candidate not in _exhausted:
            settings.set("gemini_model", candidate)
            return


def _generate(client, types, model, contents, system_prompt: str) -> str:
    """One attempt, retrying without thinking_config if the model rejects it."""
    for use_thinking in (True, False):
        options = {
            "system_instruction": system_prompt,
            "temperature": _TEMPERATURE,
            "max_output_tokens": _MAX_OUTPUT_TOKENS,
        }
        if use_thinking:
            # Disabling pre-answer reasoning cuts seconds of latency. Some
            # Gemini 3.x models (gemini-3.6-flash, gemini-flash-latest) reject
            # the field with a bare 400 INVALID_ARGUMENT, hence the retry.
            options["thinking_config"] = types.ThinkingConfig(
                thinking_budget=_GEMINI_THINKING_BUDGET
            )
        try:
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(**options),
            )
        except Exception as e:
            if use_thinking and _is_bad_argument(e):
                continue
            raise

        text = (response.text or "").strip()
        if not text:
            # Safety filter or an empty candidate. Treat as failure so Ollama
            # gets a turn rather than showing the user a blank bubble.
            raise RuntimeError("Gemini returned no text")
        return text

    raise RuntimeError("Gemini rejected every request shape")


def _is_missing_model(error: Exception) -> bool:
    text = str(error).lower()
    return "404" in text or "not_found" in text or "not found" in text


def _is_quota(error: Exception) -> bool:
    text = str(error).lower()
    return "429" in text or "resource_exhausted" in text or "quota" in text


def _is_bad_argument(error: Exception) -> bool:
    text = str(error).lower()
    return "400" in text or "invalid_argument" in text


def reset_client():
    """Forces a new client on the next call — call after the key changes.

    Also clears the exhausted-model set: a different key has its own quota.
    """
    global _client, _client_key
    with _lock:
        _client = None
        _client_key = None
        _exhausted.clear()


# ── Ollama ─────────────────────────────────────────────────────────────────────

_OLLAMA_OPTIONS = {
    "temperature": _TEMPERATURE,
    "num_ctx": 4096,
    "num_predict": _MAX_OUTPUT_TOKENS,
}


def _ollama(messages, system_prompt: str) -> str:
    import ollama

    response = ollama.chat(
        model=settings.get("ollama_model"),
        messages=[{"role": "system", "content": system_prompt}] + list(messages),
        options=_OLLAMA_OPTIONS,
    )
    return response["message"]["content"]


if __name__ == "__main__":
    import sys

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

    print(f"backend setting : {settings.get('backend')}")
    print(f"gemini key      : {'set' if settings.gemini_key() else 'NOT SET'}")
    print(f"would try first : {available_backend()}\n")

    for probe in ["Say hi in one short sentence.", "வணக்கம், நல்லா இருக்கியா?"]:
        reply = chat([{"role": "user", "content": probe}], "You are a friendly assistant.")
        print(f"  in  : {probe}")
        print(f"  out : {reply}")
        print(f"  via : {last_backend()}   {last_error() or ''}\n")

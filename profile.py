"""
Personal Assistant — What it knows about you

A flat, human-readable list of facts, stored in profile.json and injected into
every system prompt. This is what turns "a chatbot" into "someone who knows me":
without it, every conversation starts from zero.

Two ways in, matching how people actually behave:

  • You tell it        — "remember that my sister's name is Divya"
  • You edit it        — the Profile panel in the UI lists every fact, and you
                         can add, change or delete any of them

Nothing is saved silently. Every fact here got here because you asked for it,
which means the panel is always the whole truth about what it knows. That's
deliberate — a memory you can't audit is one you can't trust.

Facts are plain sentences rather than key/value pairs. "My exam is on Friday
the 14th" carries context that {"exam": "Friday"} loses, and the model reads
sentences better anyway.
"""

import json
import os
import re
import threading
from datetime import datetime

import config

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), config.PROFILE_FILE)

_lock = threading.Lock()
_cache = None

# Cap so the system prompt can't grow without bound. At ~100 facts the oldest
# start getting dropped from the prompt (never from the file).
MAX_FACTS_IN_PROMPT = 100


def _load():
    global _cache
    if _cache is not None:
        return _cache
    try:
        with open(_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        _cache = data if isinstance(data, list) else []
    except (OSError, ValueError):
        _cache = []
    return _cache


def _save():
    try:
        temp = _PATH + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(_cache, f, indent=2, ensure_ascii=False)
        os.replace(temp, _PATH)
    except OSError:
        pass


# ── Public API ─────────────────────────────────────────────────────────────────


def all_facts():
    """[{'text': ..., 'added': ISO8601}] oldest first."""
    return list(_load())


def add(text: str) -> bool:
    """Saves a fact. Returns False if it's blank or already known."""
    text = " ".join(text.split()).strip(" .")
    if not text:
        return False
    with _lock:
        facts = _load()
        if any(_same(f["text"], text) for f in facts):
            return False
        facts.append({"text": text, "added": datetime.now().isoformat(timespec="seconds")})
        _save()
    return True


def remove(index: int) -> bool:
    with _lock:
        facts = _load()
        if 0 <= index < len(facts):
            facts.pop(index)
            _save()
            return True
    return False


def replace(index: int, text: str) -> bool:
    text = " ".join(text.split()).strip(" .")
    if not text:
        return False
    with _lock:
        facts = _load()
        if 0 <= index < len(facts):
            facts[index]["text"] = text
            _save()
            return True
    return False


def forget_matching(query: str):
    """Removes facts mentioning every word in query. Returns what was removed."""
    words = [w for w in re.findall(r"\w+", query.lower()) if w not in _STOPWORDS]
    if not words:
        return []
    with _lock:
        facts = _load()
        removed = [f for f in facts if all(w in f["text"].lower() for w in words)]
        if removed:
            _cache[:] = [f for f in facts if f not in removed]
            _save()
    return [f["text"] for f in removed]


def clear() -> int:
    with _lock:
        count = len(_load())
        _cache.clear()
        _save()
    return count


def as_prompt_block() -> str:
    """The facts, formatted for injection into the system prompt. '' if none."""
    facts = _load()
    if not facts:
        return ""
    recent = facts[-MAX_FACTS_IN_PROMPT:]
    lines = "\n".join(f"- {f['text']}" for f in recent)
    return (
        "\nWhat you know about this person (they told you these — use them "
        "naturally, don't recite them back as a list):\n" + lines + "\n"
    )


def _same(a: str, b: str) -> bool:
    return _key(a) == _key(b)


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9஀-௿]+", "", text.lower())


_STOPWORDS = {
    "the", "a", "an", "my", "me", "i", "that", "about", "is", "was",
    "everything", "all", "you", "know", "your", "forget", "remember",
}


# ── Natural-language commands ──────────────────────────────────────────────────
#
# tasks.quick_match() routes these here before the LLM is consulted, so saving a
# fact is deterministic — it can't depend on the model deciding to cooperate.

_REMEMBER = re.compile(
    r"^\s*(?:hey\s+\w+[,\s]+)?(?:can\s+you\s+|could\s+you\s+|please\s+)*"
    r"(?:remember|note|keep\s+in\s+mind|don'?t\s+forget|save)\s+"
    r"(?:that\s+|this[:\s]+|about\s+)?(?P<fact>.+?)\s*[.!]*\s*$",
    re.IGNORECASE,
)
_FORGET = re.compile(
    r"^\s*(?:hey\s+\w+[,\s]+)?(?:can\s+you\s+|please\s+)*"
    r"(?:forget|delete|remove)\s+(?:that\s+|about\s+|the\s+fact\s+that\s+)?"
    r"(?P<what>.+?)\s*[.!]*\s*$",
    re.IGNORECASE,
)
_WHAT_YOU_KNOW = re.compile(
    r"^\s*(?:what\s+(?:do\s+)?you\s+(?:know|remember)(?:\s+about\s+me)?"
    r"|what'?s?\s+in\s+my\s+profile"
    r"|show\s+(?:me\s+)?(?:my\s+)?(?:profile|memory|facts)"
    r"|list\s+(?:what\s+you\s+know|my\s+facts))\s*[?.!]*\s*$",
    re.IGNORECASE,
)
_FORGET_ALL = re.compile(
    r"^\s*forget\s+everything(?:\s+about\s+me)?\s*[.!]*\s*$", re.IGNORECASE
)

# "remember to call mum at 5" is a reminder, not a fact. reminders.py is checked
# first in tasks.py, but this guards the case where no time was given.
_LOOKS_LIKE_REMINDER = re.compile(r"^\s*to\s+\w+", re.IGNORECASE)


def try_parse_command(text: str):
    """Returns a reply string if this was a memory command, else None."""
    if _FORGET_ALL.match(text):
        count = clear()
        return (
            f"Done — wiped all {count} things I knew about you."
            if count
            else "I didn't know anything about you yet."
        )

    if _WHAT_YOU_KNOW.match(text):
        facts = all_facts()
        if not facts:
            return (
                "Nothing yet! Tell me something like \"remember that I'm "
                "allergic to peanuts\" and I'll hold on to it."
            )
        return "Here's what I know about you: " + "; ".join(
            _to_second_person(f["text"]) for f in facts
        ) + "."

    match = _REMEMBER.match(text)
    if match:
        fact = match.group("fact").strip()
        if _LOOKS_LIKE_REMINDER.match(fact):
            return None  # let the LLM ask them for a time instead
        # Stored third-person because the fact lives in the system prompt
        # describing someone else, but echoed back in the user's own words —
        # "I'll remember that their sister's name is Divya" is a strange thing
        # to say to the person whose sister it is.
        spoken = fact.rstrip(" .")
        if add(_to_third_person(fact)):
            return f"Got it — I'll remember that {spoken}."
        return f"I already knew that {spoken}."

    match = _FORGET.match(text)
    if match:
        removed = forget_matching(match.group("what"))
        if removed:
            return "Forgotten: " + "; ".join(_to_second_person(r) for r in removed) + "."
        return f"I don't have anything about \"{match.group('what')}\" saved."

    return None


# Rewrites "I hate coriander" -> "they hate coriander" so the fact still reads
# correctly when it's sitting in the system prompt describing someone else.
_PRONOUN_SWAPS = [
    (r"\bI\s+am\b", "they are"),
    (r"\bI'm\b", "they are"),
    (r"\bI\s+have\b", "they have"),
    (r"\bI've\b", "they have"),
    (r"\bI\s+was\b", "they were"),
    (r"\bI\s+will\b", "they will"),
    (r"\bI'll\b", "they will"),
    (r"\bI\s+don'?t\b", "they don't"),
    (r"\bI\b", "they"),
    (r"\bmy\b", "their"),
    (r"\bmine\b", "theirs"),
    (r"\bme\b", "them"),
    (r"\bmyself\b", "themselves"),
]


def _to_third_person(fact: str) -> str:
    for pattern, replacement in _PRONOUN_SWAPS:
        fact = re.sub(pattern, replacement, fact)
    # "they is" / "they has" fall out of the naive swaps above.
    fact = re.sub(r"\bthey\s+is\b", "they are", fact, flags=re.IGNORECASE)
    fact = re.sub(r"\bthey\s+has\b", "they have", fact, flags=re.IGNORECASE)
    return fact[0].lower() + fact[1:] if fact else fact


# The inverse, for showing stored facts back to the person they're about.
_SECOND_PERSON_SWAPS = [
    (r"\bthey\s+are\b", "you are"),
    (r"\bthey\s+have\b", "you have"),
    (r"\bthey\s+were\b", "you were"),
    (r"\bthey\s+will\b", "you will"),
    (r"\bthey\s+don'?t\b", "you don't"),
    (r"\bthemselves\b", "yourself"),
    (r"\btheirs\b", "yours"),
    (r"\btheir\b", "your"),
    (r"\bthem\b", "you"),
    (r"\bthey\b", "you"),
]


def _to_second_person(fact: str) -> str:
    for pattern, replacement in _SECOND_PERSON_SWAPS:
        fact = re.sub(pattern, replacement, fact, flags=re.IGNORECASE)
    return fact


if __name__ == "__main__":
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    probes = [
        "remember that my sister's name is Divya",
        "remember I hate coriander",
        "hey Ace, please remember that my exam is on Friday",
        "what do you know about me",
        "remember that my sister's name is Divya",
        "forget about coriander",
        "what do you know about me",
        "remind me to call mum in 10 minutes",
        "remember to call mum",
    ]
    for probe in probes:
        print(f"{probe:52} -> {try_parse_command(probe)}")

    print("\nstored:", json.dumps(all_facts(), indent=2, ensure_ascii=False))
    print("\nprompt block:", as_prompt_block())
    clear()

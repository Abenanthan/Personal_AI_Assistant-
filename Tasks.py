"""
Personal Assistant — Task Executor

Handles obvious commands directly by pattern match (BEFORE the LLM is even
called) since small local models don't reliably self-trigger actions just from
instructions. Reminders are handled separately in reminders.py.

Intent matching is deliberately loose. The old version only fired on text
starting with exactly "open ", so "launch Spotify", "can you open WhatsApp" and
"chrome thora" all fell through to the LLM, which can't actually open anything.
Now a request is recognised by verb anywhere in a leading command phrase, in
English or Tamil word order.

WEB_SHORTCUTS covers things that are websites rather than installed apps.
Anything else falls through to app_launcher.py, which discovers whatever is
actually installed on this machine — including Store apps — and scores the
spoken name against it.
"""

import os
import re
import subprocess
import sys
import webbrowser

import app_launcher
import profile
import reminders
from translate_utils import TAMIL, detect, to_english, to_tamil

# Websites, not installed apps — app_launcher can't find these, so they're
# checked first. Extend freely.
WEB_SHORTCUTS = {
    "mail": "https://mail.google.com",
    "gmail": "https://mail.google.com",
    "email": "https://mail.google.com",
    "inbox": "https://mail.google.com",
    "youtube": "https://www.youtube.com",
    "yt": "https://www.youtube.com",
    "google": "https://www.google.com",
    "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com",
    "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com",
    "calendar": "https://calendar.google.com",
    "google calendar": "https://calendar.google.com",
    "translate": "https://translate.google.com",
    "github": "https://github.com",
    "chatgpt": "https://chat.openai.com",
    "claude": "https://claude.ai",
    "gemini": "https://gemini.google.com",
    "stackoverflow": "https://stackoverflow.com",
    "stack overflow": "https://stackoverflow.com",
    "linkedin": "https://www.linkedin.com",
    "instagram": "https://www.instagram.com",
    "whatsapp web": "https://web.whatsapp.com",
    "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.in",
    "wikipedia": "https://www.wikipedia.org",
    "classroom": "https://classroom.google.com",
    "google classroom": "https://classroom.google.com",
}

# English: verb leads. "hey Ace, could you please open up the WhatsApp app for me"
_OPEN_LEADING = re.compile(
    r"""^\s*
        (?:(?:hey|ok|okay|hi)\s+\w+\s*[,]?\s+)?            # "hey Ace,"  (whole
                                                           # group optional, but
                                                           # the greeting word is
                                                           # required inside it —
                                                           # a bare \w* here eats
                                                           # the app name in
                                                           # "spotify open pannu")
        (?:can|could|will|would)?\s*(?:you|u)?\s*
        (?:please|plz|pls|kindly)?\s*
        (?:open|launch|start|run|execute|play|fire\s+up|
           pull\s+up|bring\s+up|boot\s+up|go\s+to|goto|
           show\s+me|take\s+me\s+to)\s+
        (?:up\s+)?(?:the\s+|my\s+|a\s+|an\s+)?
        (?P<target>.+?)
        \s*(?:\s(?:app|application|program|software|website|site|page))?
        \s*(?:for\s+me|for\s+us|please|plz|pls|now|da|machan|bro)?
        \s*[.!?]*\s*$
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Tanglish / Tamil word order: target leads, verb trails.
# "chrome thora", "spotify open pannu", "youtube podu"
_OPEN_TRAILING = re.compile(
    r"""^\s*
        (?P<target>.+?)\s+
        (?:open\s*(?:pannu|panren|pannunga)?|
           thora|thoranga|thira|thiranga|thirakka|thirakkanum|
           podu|podunga|potru|
           kaattu|kaamikka|kaaminga)
        \s*(?:da|machan|bro|please|plz)?\s*[.!?]*\s*$
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Words that mean the "target" is really a question, not an app name. Without
# this, "open question: what is recursion" would be hunted for as an app.
_NOT_AN_APP = re.compile(
    r"^\s*(?:up|it|that|this|them|here|there|question|discussion|"
    r"a\s+conversation|the\s+door)\s*$",
    re.IGNORECASE,
)


def quick_match(text: str):
    """Returns a status string if text matches something we can handle directly
    (open <app>, remind me to...), else None (falls through to the LLM)."""
    language = detect(text)
    # dateparser and the intent patterns are English-only, so Tamil script is
    # translated for matching. The reply is localized back before returning.
    working = to_english(text) if language == TAMIL else text

    # Reminders first: "remember to call mum at 5" is a reminder, not a fact,
    # and both modules would otherwise claim it.
    reminder_result = reminders.try_parse_reminder(text)
    if reminder_result:
        return reminder_result

    memory_result = profile.try_parse_command(working)
    if memory_result:
        return _localize(memory_result, language)

    target = _open_target(working)
    if target:
        return _localize(_open(target), language)

    return None


def _open_target(text: str):
    """Extracts what the user wants opened, or None if this isn't an open request."""
    for pattern in (_OPEN_LEADING, _OPEN_TRAILING):
        match = pattern.match(text.strip())
        if not match:
            continue
        target = match.group("target").strip(" \t.,!?\"'")
        if target and not _NOT_AN_APP.match(target):
            return target
    return None


def _open(target: str) -> str:
    key = target.lower().strip()

    url = WEB_SHORTCUTS.get(key)
    if url:
        _open_url(url)
        return f"Opening {target}."

    # An installed app beats a guessed URL — "open youtube" should use the
    # YouTube app if it's installed, and only fall back to the website.
    result = app_launcher.launch_app(target)
    if not result.startswith("I couldn't find"):
        return result

    # Bare domain typed directly: "open github.com"
    if re.match(r"^[\w-]+(?:\.[\w-]+)+$", key):
        _open_url(f"https://{key}")
        return f"Opening {target}."

    return result


def _open_url(url: str):
    try:
        webbrowser.open(url)
    except Exception:
        # webbrowser can fail when no default browser is registered.
        if sys.platform.startswith("win"):
            subprocess.Popen(["cmd", "/c", "start", "", url])
        elif sys.platform.startswith("darwin"):
            subprocess.Popen(["open", url])
        else:
            subprocess.Popen(["xdg-open", url])


def _localize(message: str, language: str) -> str:
    return to_tamil(message) if language == TAMIL else message


def run(action: dict) -> str:
    """Executes an [ACTION: ...] tag from the LLM (used for things quick_match doesn't catch,
    like opening a specific file by path)."""
    action_type = action.get("type")
    args = action.get("args", {})

    if action_type == "open_file":
        path = args.get("path")
        if not path:
            return "No file path given."
        # Small models copy the example path out of the system prompt verbatim,
        # so a tag alone is not evidence the user asked for anything. Requiring
        # the file to exist filters those out silently rather than reporting a
        # confident "Opened C:/Users/example/Documents/notes.txt".
        if _is_placeholder(path) or not os.path.exists(path):
            return f"I don't see a file at {path} — can you give me the full path?"
        try:
            _open_path(path)
            return f"Opened {path}."
        except Exception as e:
            return f"Couldn't open {path}: {e}"

    if action_type == "open_app":
        name = args.get("name")
        if not name:
            return "No app name given."
        return app_launcher.launch_app(name)

    return f"Unknown action: {action_type}"


# The stock example path from SYSTEM_PROMPT, plus the usual invented stand-ins.
_PLACEHOLDER_PATH = re.compile(
    r"(?:users[/\\]example|[/\\]path[/\\]to[/\\]|your[_-]?file|filename\.|"
    r"example\.(?:txt|com)|<[^>]+>)",
    re.IGNORECASE,
)


def _is_placeholder(path: str) -> bool:
    return bool(_PLACEHOLDER_PATH.search(path))


def _open_path(path: str):
    if sys.platform.startswith("darwin"):
        subprocess.Popen(["open", path])
    elif sys.platform.startswith("win"):
        import os

        os.startfile(path)  # noqa
    else:
        subprocess.Popen(["xdg-open", path])


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    # Intent extraction only — nothing is actually launched here.
    probes = [
        "open whatsapp",
        "launch calculator",
        "start notepad",
        "can you open chrome",
        "hey Ace, could you please open up the WhatsApp app for me",
        "run vs code",
        "pull up youtube",
        "go to github",
        "chrome thora",
        "youtube podu",
        "spotify open pannu",
        "show me the calculator",
        "open github.com",
        "what is the capital of France",
        "i want to open up about something",
        "remind me to call mum in 10 minutes",
    ]
    for probe in probes:
        print(f"{probe:58} -> {_open_target(probe) or '(not an open request)'}")

"""
Personal Assistant — Reminders

Real scheduling: SQLite for persistence + APScheduler for firing + dateparser
for the natural-language times. Reminders survive restarts — start() reloads
anything still pending and re-arms it.

When one fires it plays a chime and speaks the task aloud, in the language it
was set in, then hands the text to on_fire so the UI can show it too. The audio
happens here rather than in the UI on purpose: an alarm you set an hour ago
should go off even if the window is minimised or the UI callback breaks.

Language handling mirrors brain.py. Tamil script is translated to English before
parsing, because dateparser has no Tamil locale. Tanglish is normalised by hand
first ("10 nimisham la", "5 maniku", "naalaikku") since it isn't translatable —
see translate_utils.py for why.
"""

import os
import re
import sqlite3
import threading
from datetime import datetime

import voice
from config import REMINDER_DB
from translate_utils import TAMIL, detect, to_english, to_tamil

# ui.py assigns its _on_reminder_fired method here at startup. Signature:
#   on_fire(message: str, language: str)
on_fire = None

_scheduler = None
_lock = threading.Lock()

_DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), REMINDER_DB)


# ── Public API ─────────────────────────────────────────────────────────────────


def start():
    """Opens the store and re-arms every reminder that hasn't fired yet."""
    _init_db()
    scheduler = _get_scheduler()
    if scheduler is None:
        return

    now = datetime.now()
    for reminder_id, task, fire_at, language in _pending():
        if fire_at <= now:
            # Missed while the app was closed — fire it now rather than drop it
            # silently. Better a late reminder than none.
            _fire(reminder_id, task, language, late=True)
        else:
            _arm(reminder_id, task, fire_at, language)


def try_parse_reminder(text: str):
    """Detects and schedules a natural-language reminder.

    Returns a confirmation string (in the user's language) if the text was a
    reminder command, otherwise None so tasks.quick_match falls through to the
    LLM. Also handles "what are my reminders" and "cancel my reminders".
    """
    language = detect(text)
    working = to_english(text) if language == TAMIL else _normalize_tanglish(text)
    lowered = working.lower().strip()

    if _matches(lowered, _LIST_TRIGGERS):
        return _localize(_describe_pending(), language)

    if _matches(lowered, _CANCEL_TRIGGERS):
        count = cancel_all()
        if count == 0:
            return _localize("You don't have any reminders set.", language)
        word = "reminder" if count == 1 else "reminders"
        return _localize(f"Cleared {count} {word}.", language)

    if not _matches(lowered, _SET_TRIGGERS):
        return None

    fire_at, task = _parse(working)

    if fire_at is None:
        return _localize(
            "I can set that, but I need a time — try \"remind me to "
            f"{task or 'call mum'} in 10 minutes\" or \"at 5pm\".",
            language,
        )

    if fire_at <= datetime.now():
        return _localize("That time has already passed — give me one in the future.", language)

    if not task:
        # "wake me up at 6am" carries its whole meaning in the trigger phrase,
        # so stripping the lead-in leaves nothing behind.
        task = "wake up" if _matches(lowered, ("wake me", "alarm")) else "your reminder"

    reminder_id = _save(task, fire_at, language)
    _arm(reminder_id, task, fire_at, language)
    return _localize(f"Done — I'll remind you to {task} {_friendly(fire_at)}.", language)


def list_pending():
    """[(id, task, fire_at, language)] for everything still scheduled."""
    return _pending()


def cancel_all() -> int:
    """Cancels every pending reminder. Returns how many were cleared."""
    pending = _pending()
    scheduler = _get_scheduler()
    for reminder_id, _task, _fire_at, _language in pending:
        if scheduler:
            try:
                scheduler.remove_job(_job_id(reminder_id))
            except Exception:
                pass  # already fired or never armed
        _mark_done(reminder_id)
    return len(pending)


def shutdown():
    global _scheduler
    with _lock:
        if _scheduler is not None:
            try:
                _scheduler.shutdown(wait=False)
            except Exception:
                pass
            _scheduler = None


# ── Parsing ────────────────────────────────────────────────────────────────────

_SET_TRIGGERS = (
    "remind me", "set a reminder", "set reminder", "reminder to", "reminder for",
    "remind us", "wake me", "set an alarm", "set alarm", "alert me",
    "remind pannu", "nyabagam", "gnabagam", "ninaivupaduthu",
)
_LIST_TRIGGERS = (
    "my reminders", "list reminders", "what reminders", "show reminders",
    "any reminders", "pending reminders",
)
_CANCEL_TRIGGERS = (
    "cancel reminder", "cancel my reminder", "cancel all reminder",
    "clear reminder", "clear my reminder", "delete reminder", "remove reminder",
    "stop reminder",
)

# Tanglish time vocabulary, mapped to something dateparser understands. Applied
# before parsing; order matters, so this is a list rather than a dict.
_TANGLISH_TIME = [
    (r"\bnaalaikk?u\b|\bnaalai\b|\bnalaiku\b", "tomorrow"),
    (r"\binn?aikk?u\b|\binnik?u\b|\bindru\b", "today"),
    (r"\bkaalai(?:yil)?\b", "morning"),
    (r"\bmaalai(?:yil)?\b", "evening"),
    (r"\braa?thri(?:yil)?\b|\biravu\b", "night"),
    # "5 maniku" / "5 mani kku" -> "at 5"
    (r"\b(\d{1,2})\s*mani(?:kk?u)?\b", r"at \1"),
    # "10 nimisham la" / "10 nimidathula" -> "in 10 minutes". The trailing
    # locative particle has to be swallowed here, or the next rule sees
    # "10 minutes la" and prepends a second "in".
    (r"\b(\d+)\s*nimi(?:sham|dam|dath)\w*\s*(?:la|le|la)?\b", r"in \1 minutes"),
    # "10 minutes la" / "2 hours kku" -> "in 10 minutes"
    (r"\b(?<!in )(\d+)\s*(minutes?|mins?|hours?|hrs?|days?)\s*(?:la|le|kku|ku)\b", r"in \1 \2"),
]

# Tamil particles and pronouns that survive normalisation and would otherwise
# end up glued to the task text ("remind me to enakku drink water").
_TANGLISH_FILLER = re.compile(
    r"\b(?:enakku|enaku|enka|naan|naa|nee|neenga|unakku|nu|nnu|endru|"
    r"konjam|please|pannu|panren)\b",
    re.IGNORECASE,
)

# Time expressions we recognise and cut out of the task text. Ordered longest
# form first so "tomorrow at 5pm" wins over a bare "at 5pm".
_TIME_PHRASE = re.compile(
    r"""\b(
          (?:tomorrow|tonight|today|day\safter\stomorrow)
              (?:\s+(?:morning|afternoon|evening|night))?
              (?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?
        | (?:in|after|within)\s+(?:an?\s+|\d+\s*)?
              (?:half\s+an?\s+)?
              (?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?)
        | (?:on\s+)?(?:next\s+)?
              (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)
              (?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?
        | at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm|o'?clock)?
              (?:\s+(?:in\s+the\s+)?(?:morning|afternoon|evening|night))?
        | \d{1,2}(?::\d{2})\s*(?:am|pm)?
        | \d{1,2}\s*(?:am|pm)
      )\b""",
    re.IGNORECASE | re.VERBOSE,
)

# Everything that can introduce the reminder itself, stripped off the front.
_LEAD_IN = re.compile(
    r"^\s*(?:hey\s+\w+[,\s]+)?"
    r"(?:can\s+you\s+|could\s+you\s+|please\s+|plz\s+)*"
    r"(?:remind\s+(?:me|us)|set\s+(?:a\s+|an\s+)?(?:reminder|alarm)"
    r"|alert\s+me|wake\s+me(?:\s+up)?|reminder)"
    r"\s*(?:to|that|about|for|:)?\s*",
    re.IGNORECASE,
)

_TRAILING_JUNK = re.compile(r"^(?:to|that|about|for|and|,|\.|-)\s+|\s*[,.\-]+\s*$", re.IGNORECASE)


def _normalize_tanglish(text: str) -> str:
    for pattern, replacement in _TANGLISH_TIME:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    # "... nu remind pannu" / "... nnu ninaivupaduthu" — the trigger trails the
    # task in Tamil word order, so move it to the front to match English shape.
    trailing = re.search(
        r"^(.*?)\s*(?:nu|nnu|endru)?\s*(?:remind\s*pannu|nyabagam\s*paduthu|"
        r"gnabagam\s*paduthu|ninaivupaduthu)\s*$",
        text,
        re.IGNORECASE,
    )
    if trailing and trailing.group(1).strip():
        text = f"remind me to {trailing.group(1).strip()}"
    return text


def _parse(text: str):
    """Returns (fire_at | None, task)."""
    body = _LEAD_IN.sub("", text, count=1).strip()

    match = _TIME_PHRASE.search(body)
    if not match:
        return None, _clean_task(body)

    fire_at = _to_datetime(match.group(0))
    task = _clean_task(body[: match.start()] + " " + body[match.end() :])
    return fire_at, task


def _to_datetime(phrase: str):
    try:
        import dateparser
    except ImportError:
        return _fallback_relative(phrase)

    result = dateparser.parse(
        phrase,
        settings={
            # "at 5pm" said at 6pm means 5pm tomorrow, not five hours ago.
            "PREFER_DATES_FROM": "future",
            "RETURN_AS_TIMEZONE_AWARE": False,
            "RELATIVE_BASE": datetime.now(),
        },
    )
    return result or _fallback_relative(phrase)


_RELATIVE = re.compile(
    r"(?:in|after|within)\s+(?:(\d+)|an?|(half)\s+an?)\s*"
    r"(second|sec|minute|min|hour|hr|day|week)s?",
    re.IGNORECASE,
)
_UNIT_SECONDS = {
    "second": 1, "sec": 1, "minute": 60, "min": 60,
    "hour": 3600, "hr": 3600, "day": 86400, "week": 604800,
}


def _fallback_relative(phrase: str):
    """Handles "in 10 minutes" without dateparser installed."""
    from datetime import timedelta

    match = _RELATIVE.search(phrase)
    if not match:
        return None
    count, half, unit = match.group(1), match.group(2), match.group(3).lower()
    amount = 0.5 if half else (int(count) if count else 1)
    return datetime.now() + timedelta(seconds=amount * _UNIT_SECONDS[unit])


def _clean_task(text: str) -> str:
    task = " ".join(_TANGLISH_FILLER.sub(" ", text).split())
    previous = None
    while task and task != previous:
        previous = task
        task = _TRAILING_JUNK.sub("", task).strip()
    return task


def _friendly(fire_at: datetime) -> str:
    minutes = int((fire_at - datetime.now()).total_seconds() // 60)
    if minutes < 1:
        return "in a few seconds"
    if minutes < 60:
        return f"in {minutes} minute{'s' if minutes != 1 else ''}"

    # Windows strftime uses %#I where glibc uses %-I to strip the leading zero.
    stamp = fire_at.strftime("%#I:%M %p" if os.name == "nt" else "%-I:%M %p")
    if fire_at.date() == datetime.now().date():
        return f"at {stamp}"
    return f"on {fire_at.strftime('%a %d %b')} at {stamp}"


def _matches(lowered: str, triggers) -> bool:
    return any(trigger in lowered for trigger in triggers)


def _localize(message: str, language: str) -> str:
    return to_tamil(message) if language == TAMIL else message


def _describe_pending() -> str:
    pending = _pending()
    if not pending:
        return "You don't have any reminders set."
    lines = [f"{task} — {_friendly(fire_at)}" for _id, task, fire_at, _lang in pending]
    head = "Here's what you've got:" if len(lines) > 1 else "You've got one:"
    return head + " " + "; ".join(lines) + "."


# ── Scheduling ─────────────────────────────────────────────────────────────────


def _get_scheduler():
    global _scheduler
    with _lock:
        if _scheduler is None:
            try:
                from apscheduler.schedulers.background import BackgroundScheduler

                _scheduler = BackgroundScheduler(daemon=True)
                _scheduler.start()
            except Exception:
                return None
        return _scheduler


def _job_id(reminder_id: int) -> str:
    return f"reminder-{reminder_id}"


def _arm(reminder_id: int, task: str, fire_at: datetime, language: str):
    scheduler = _get_scheduler()
    if scheduler is None:
        # No APScheduler — fall back to a plain timer thread. Less precise and
        # it won't survive a restart mid-wait, but it still goes off.
        delay = max(0.0, (fire_at - datetime.now()).total_seconds())
        timer = threading.Timer(delay, _fire, args=(reminder_id, task, language))
        timer.daemon = True
        timer.start()
        return

    from apscheduler.triggers.date import DateTrigger

    scheduler.add_job(
        _fire,
        trigger=DateTrigger(run_date=fire_at),
        args=(reminder_id, task, language),
        id=_job_id(reminder_id),
        replace_existing=True,
        misfire_grace_time=None,  # fire even if the machine was busy or asleep
    )


def _fire(reminder_id: int, task: str, language: str, late: bool = False):
    _mark_done(reminder_id)

    spoken = _reminder_phrase(task, language, late)

    # Audio first and unconditionally — this is the whole point of a reminder.
    try:
        voice.chime()
        voice.speak(spoken, language)
    except Exception:
        pass

    if on_fire:
        try:
            on_fire(f"⏰  {spoken}", language)
        except Exception:
            pass


def _reminder_phrase(task: str, language: str, late: bool) -> str:
    if language == TAMIL:
        base = to_tamil(f"Reminder: {task}")
        return base if not late else to_tamil(f"You missed this one: {task}")
    prefix = "Heads up, you asked me to remind you to" if not late else \
             "You missed this while I was closed — you wanted to"
    return f"{prefix} {task}."


# ── Storage ────────────────────────────────────────────────────────────────────


def _connect():
    # check_same_thread=False: APScheduler fires on its own thread, the UI reads
    # on the Tk thread. Every access here is a single short statement, so
    # SQLite's own locking is enough.
    return sqlite3.connect(_DB_PATH, check_same_thread=False)


def _init_db():
    with _connect() as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS reminders (
                   id         INTEGER PRIMARY KEY AUTOINCREMENT,
                   task       TEXT    NOT NULL,
                   fire_at    TEXT    NOT NULL,
                   language   TEXT    NOT NULL DEFAULT 'english',
                   created_at TEXT    NOT NULL,
                   done       INTEGER NOT NULL DEFAULT 0
               )"""
        )


def _save(task: str, fire_at: datetime, language: str) -> int:
    with _connect() as conn:
        cursor = conn.execute(
            "INSERT INTO reminders (task, fire_at, language, created_at) VALUES (?, ?, ?, ?)",
            (task, fire_at.isoformat(), language, datetime.now().isoformat()),
        )
        return cursor.lastrowid


def _pending():
    try:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT id, task, fire_at, language FROM reminders WHERE done = 0 ORDER BY fire_at"
            ).fetchall()
    except sqlite3.Error:
        return []
    return [
        (row[0], row[1], datetime.fromisoformat(row[2]), row[3]) for row in rows
    ]


def _mark_done(reminder_id: int):
    try:
        with _connect() as conn:
            conn.execute("UPDATE reminders SET done = 1 WHERE id = ?", (reminder_id,))
    except sqlite3.Error:
        pass


if __name__ == "__main__":
    import sys
    import time

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    voice.enabled = False  # keep the parser test quiet
    start()

    samples = [
        "remind me to call mum in 10 minutes",
        "set a reminder for 5 pm to take medicine",
        "hey Ace, can you remind me to submit the report tomorrow at 9am",
        "remind me to drink water in 2 hours",
        "enakku 10 nimisham la water kudika nu remind pannu",
        "wake me up at 6am",
        "remind me to breathe",
        "what are my reminders",
    ]
    for sample in samples:
        print(f"{sample!r}\n  -> {try_parse_reminder(sample)}\n")

    print("Scheduling a 3-second reminder to prove firing works…")
    on_fire = lambda message, language: print(f"  FIRED: {message}")
    print(try_parse_reminder("remind me to check the oven in 3 seconds"))
    time.sleep(5)
    cancel_all()

"""
Personal Assistant — Reminders
Phase D: full SQLite + APScheduler implementation.
For now, stubs are provided so the rest of the app loads without errors.
"""

# ui.py assigns its _on_reminder_fired method here at startup.
on_fire = None


def try_parse_reminder(text: str):
    """
    Detect natural-language reminder phrases such as
      "remind me to call mum in 10 minutes"
      "set a reminder for 5 pm to take medicine"
    Returns a friendly reply string if it looks like a reminder command,
    otherwise returns None (so tasks.quick_match passes through to the LLM).

    Full scheduling will be implemented in Phase D (SQLite + APScheduler).
    """
    lowered = text.lower().strip()
    triggers = ("remind me", "set a reminder", "set reminder", "reminder to")
    if any(t in lowered for t in triggers):
        return (
            "Got it! (Reminder scheduling is coming in Phase D — "
            "I've noted your request but can't set a timer yet.)"
        )
    return None

"""
Personal Assistant — Task Executor
Handles obvious commands directly by keyword match (BEFORE the LLM is even
called) since small local models don't reliably self-trigger actions just
from instructions. Reminders are handled separately in reminders.py.
"""

import subprocess
import sys
import webbrowser

import reminders

# App name -> how to launch it, per platform. Extend this as you need more apps.
# Windows Store apps (like WhatsApp) are launched via their registered URI
# protocol where possible; this only works if the app is actually installed.
APP_COMMANDS = {
    "mail": {
        "darwin": ["open", "https://mail.google.com"],
        "windows": ["cmd", "/c", "start", "https://mail.google.com"],
        "linux": ["xdg-open", "https://mail.google.com"],
    },
    "browser": {
        "darwin": ["open", "-a", "Safari"],
        "windows": ["cmd", "/c", "start", "https://google.com"],
        "linux": ["xdg-open", "https://google.com"],
    },
    "notepad": {
        "windows": ["notepad.exe"],
        "darwin": ["open", "-a", "TextEdit"],
        "linux": ["gedit"],
    },
    "calculator": {
        "windows": ["calc.exe"],
        "darwin": ["open", "-a", "Calculator"],
        "linux": ["gnome-calculator"],
    },
    "whatsapp": {
        "windows": ["cmd", "/c", "start", "whatsapp:"],
        "darwin": ["open", "-a", "WhatsApp"],
        "linux": ["xdg-open", "whatsapp://"],
    },
    "spotify": {
        "windows": ["cmd", "/c", "start", "spotify:"],
        "darwin": ["open", "-a", "Spotify"],
        "linux": ["spotify"],
    },
}


def _platform_key() -> str:
    if sys.platform.startswith("darwin"):
        return "darwin"
    if sys.platform.startswith("win"):
        return "windows"
    return "linux"


def quick_match(text: str):
    """Returns a status string if text matches something we can handle directly
    (open <app>, remind me to...), else None (falls through to the LLM)."""
    lowered = text.lower().strip()

    reminder_result = reminders.try_parse_reminder(text)
    if reminder_result:
        return reminder_result

    if lowered.startswith("open "):
        app_name = lowered[len("open "):].strip()
        return _open_app(app_name)

    return None


def _open_app(app_name: str) -> str:
    for key, commands in APP_COMMANDS.items():
        if key in app_name:
            try:
                subprocess.Popen(commands[_platform_key()])
                return f"Opening {key}."
            except Exception as e:
                return f"Tried to open {key} but hit an error: {e}"

    return (
        f"I don't know how to open '{app_name}' yet — it's not in APP_COMMANDS in tasks.py. "
        f"Add it there with the right launch command for your OS and I'll be able to open it next time."
    )


def run(action: dict) -> str:
    """Executes an [ACTION: ...] tag from the LLM (used for things quick_match doesn't catch,
    like opening a specific file by path)."""
    action_type = action.get("type")
    args = action.get("args", {})

    if action_type == "open_file":
        path = args.get("path")
        if not path:
            return "No file path given."
        try:
            _open_path(path)
            return f"Opened {path}."
        except Exception as e:
            return f"Couldn't open {path}: {e}"

    return f"Unknown action: {action_type}"


def _open_path(path: str):
    if sys.platform.startswith("darwin"):
        subprocess.Popen(["open", path])
    elif sys.platform.startswith("win"):
        import os
        os.startfile(path)  # noqa
    else:
        subprocess.Popen(["xdg-open", path])
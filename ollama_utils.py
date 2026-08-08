"""
Personal Assistant — Ollama auto-start helper
Tries to start the Ollama background server automatically so the user
never has to open a second terminal and run 'ollama serve' manually.
"""

import subprocess
import time
import requests

OLLAMA_TAGS_URL = "http://localhost:11434/api/tags"


def is_ollama_running() -> bool:
    try:
        r = requests.get(OLLAMA_TAGS_URL, timeout=1)
        return r.status_code == 200
    except requests.exceptions.RequestException:
        return False


def ensure_ollama_running(timeout_seconds: int = 20) -> bool:
    """
    Returns True once Ollama is reachable.
    If it isn't already running, silently starts 'ollama serve' in the
    background and waits up to `timeout_seconds` for it to become ready.
    """
    if is_ollama_running():
        return True

    try:
        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,   # Windows: no console popup
        )
    except (FileNotFoundError, AttributeError):
        # FileNotFoundError  → ollama not installed / not on PATH
        # AttributeError     → non-Windows (CREATE_NO_WINDOW not defined), retry without flag
        try:
            subprocess.Popen(
                ["ollama", "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except FileNotFoundError:
            return False  # Ollama not installed at all

    # Poll until the server accepts connections
    for _ in range(timeout_seconds * 2):
        if is_ollama_running():
            return True
        time.sleep(0.5)

    return False

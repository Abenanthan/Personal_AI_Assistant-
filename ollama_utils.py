"""
Personal Assistant — Ollama connection helper
Ollama needs its background server running (normally via `ollama serve`).
This tries to start it automatically if it isn't already running, so the
user never has to open a second terminal for it.
"""

import subprocess
import time

import ollama
import requests

OLLAMA_URL = "http://localhost:11434/api/tags"


def is_ollama_running() -> bool:
    try:
        response = requests.get(OLLAMA_URL, timeout=1)
        return response.status_code == 200
    except requests.exceptions.RequestException:
        return False


def list_models():
    """Returns installed model names, e.g. ['llama3.1:latest', 'gemma2:latest']."""
    try:
        result = ollama.list()
        models = result.get("models", []) if isinstance(result, dict) else result.models
        names = []
        for m in models:
            name = m.get("name") if isinstance(m, dict) else getattr(m, "model", None)
            if name:
                names.append(name)
        return names
    except Exception:
        return []


def ensure_ollama_running(timeout_seconds: int = 15) -> bool:
    """Returns True once Ollama is reachable, starting it in the background if needed."""
    if is_ollama_running():
        return True

    try:
        # Starts Ollama's server silently in the background. On Windows, the Ollama
        # desktop app usually already runs this itself — this is a fallback for
        # when it's installed but not currently running.
        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        return False  # Ollama isn't installed / not on PATH

    for _ in range(timeout_seconds * 2):
        if is_ollama_running():
            return True
        time.sleep(0.5)

    return False
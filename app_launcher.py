"""
Personal Assistant — Dynamic App Launcher

Discovers apps actually installed on the OS instead of relying on a hardcoded
dict, then matches a spoken/typed name against that list.

On Windows it merges two sources:

  1. Get-StartApps — the same list the Start menu search box uses. This is the
     important one: it includes Microsoft Store / UWP apps (WhatsApp,
     Calculator, Photos, Settings, Notepad on Win11), which have no .lnk file
     anywhere and are therefore invisible to a Start Menu folder scan. Those
     launch through shell:AppsFolder\\<AppID> rather than a file path.

  2. Start Menu .lnk files — cheap, instant, and catches the occasional
     shortcut that Get-StartApps misses.

Get-StartApps costs a second or two to run, so the merged list is cached to
disk and refreshed daily (or on demand via get_apps(refresh=True)).

Matching is score-based rather than first-hit. The old "name in spoken_name"
check meant whichever entry the dict happened to yield first could win, and a
short entry name matched almost anything. Now every candidate is scored and the
best one wins, with noise entries ("Release Notes", "Uninstall X", the six
"… : Adobe Express Photos" verbs) actively pushed down.
"""

import glob
import json
import os
import re
import subprocess
import sys
import time
from difflib import SequenceMatcher

_CACHE_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), ".app_cache.json"
)
_CACHE_MAX_AGE = 24 * 3600  # apps don't get installed that often

# Kinds of launch target.
_PATH = "path"      # a file we can hand to os.startfile
_APPID = "appid"    # a Start-menu AppID, launched via shell:AppsFolder

# What people actually say vs. what the app is really called.
_ALIASES = {
    "calc": "calculator",
    "vscode": "visual studio code",
    "vs code": "visual studio code",
    "code": "visual studio code",
    "chrome": "google chrome",
    "browser": "google chrome",
    "explorer": "file explorer",
    "files": "file explorer",
    "my computer": "file explorer",
    "cmd": "command prompt",
    "terminal": "windows terminal",
    "powershell": "windows powershell",
    "word": "microsoft word",
    "excel": "microsoft excel",
    "powerpoint": "microsoft powerpoint",
    "ppt": "microsoft powerpoint",
    "outlook": "microsoft outlook",
    "teams": "microsoft teams",
    "vlc": "vlc media player",
    "task manager": "task manager",
    "control panel": "control panel",
    "whats app": "whatsapp",
    "whatsup": "whatsapp",
    "notes": "sticky notes",
    "camera": "camera",
    "paint": "paint",
}

# Entries that are technically in the Start menu but are never what someone
# means by "open X" — docs, uninstallers, and the share-target verbs that Store
# apps register (which is why "open photos" used to be a coin flip).
_NOISE = re.compile(
    r"\b(?:uninstall|readme|read\s*me|release\s*notes|documentation|docs|"
    r"help|website|home\s*page|manual|changelog|license|licence|"
    r"command\s*line\s*client|troubleshoot)\b|:",
    re.IGNORECASE,
)

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _normalize(name: str) -> str:
    return _NON_ALNUM.sub(" ", name.lower()).strip()


# ── Discovery ──────────────────────────────────────────────────────────────────


def _start_apps() -> dict:
    """Windows Start-menu app list, including Store/UWP apps. {name: (kind, target)}"""
    apps = {}
    try:
        completed = subprocess.run(
            [
                "powershell", "-NoProfile", "-NonInteractive", "-Command",
                "Get-StartApps | ConvertTo-Json -Compress",
            ],
            capture_output=True,
            text=True,
            timeout=25,
            # Without this the console window flashes up every launch.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if completed.returncode != 0 or not completed.stdout.strip():
            return apps
        entries = json.loads(completed.stdout)
    except Exception:
        return apps

    # ConvertTo-Json collapses a single-element list into a bare object.
    if isinstance(entries, dict):
        entries = [entries]

    for entry in entries:
        name = (entry.get("Name") or "").strip()
        app_id = (entry.get("AppID") or "").strip()
        if name and app_id:
            apps[name.lower()] = (_APPID, app_id)
    return apps


def _windows_apps() -> dict:
    apps = {}
    start_menu_dirs = [
        os.path.join(os.environ.get("ProgramData", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
        os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
    ]
    for base in start_menu_dirs:
        if not base or not os.path.isdir(base):
            continue
        for path in glob.glob(os.path.join(base, "**", "*.lnk"), recursive=True):
            name = os.path.splitext(os.path.basename(path))[0].lower()
            apps[name] = (_PATH, path)

    # Get-StartApps wins on conflicts — its AppIDs launch Store apps correctly,
    # and for Win32 apps it resolves to the same target anyway.
    apps.update(_start_apps())
    return apps


def _mac_apps() -> dict:
    apps = {}
    for base in ["/Applications", os.path.expanduser("~/Applications")]:
        if os.path.isdir(base):
            for entry in os.listdir(base):
                if entry.endswith(".app"):
                    apps[entry[:-4].lower()] = (_PATH, os.path.join(base, entry))
    return apps


def _linux_apps() -> dict:
    apps = {}
    for base in ["/usr/share/applications", os.path.expanduser("~/.local/share/applications")]:
        if os.path.isdir(base):
            for entry in os.listdir(base):
                if entry.endswith(".desktop"):
                    apps[entry[:-8].lower()] = (_PATH, os.path.join(base, entry))
    return apps


def discover_apps() -> dict:
    if sys.platform.startswith("win"):
        return _windows_apps()
    if sys.platform.startswith("darwin"):
        return _mac_apps()
    return _linux_apps()


# ── Cache ──────────────────────────────────────────────────────────────────────

_APP_CACHE = None


def get_apps(refresh: bool = False) -> dict:
    global _APP_CACHE
    if _APP_CACHE is not None and not refresh:
        return _APP_CACHE

    if not refresh:
        cached = _read_cache()
        if cached is not None:
            _APP_CACHE = cached
            return _APP_CACHE

    _APP_CACHE = discover_apps()
    _write_cache(_APP_CACHE)
    return _APP_CACHE


def _read_cache():
    try:
        if time.time() - os.path.getmtime(_CACHE_PATH) > _CACHE_MAX_AGE:
            return None
        with open(_CACHE_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return {name: tuple(value) for name, value in raw.items()} or None
    except Exception:
        return None


def _write_cache(apps: dict):
    try:
        with open(_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(apps, f)
    except OSError:
        pass  # read-only install dir — just means we rediscover next run


def warm_cache():
    """Builds the app list on a background thread so the first 'open X' is instant."""
    import threading

    threading.Thread(target=get_apps, daemon=True).start()


# ── Matching ───────────────────────────────────────────────────────────────────


def _score(query: str, name: str) -> float:
    """How well an installed app `name` answers a spoken `query`. 0 means no."""
    if query == name:
        return 100.0

    query_tokens = query.split()
    name_tokens = name.split()

    if name.startswith(query + " "):
        score = 88.0
    elif set(query_tokens).issubset(name_tokens):
        # "whatsapp" inside "whatsapp business", "word" inside "microsoft word"
        score = 80.0
    elif query in name:
        score = 68.0
    elif name in query and len(name) >= 4:
        # Guarded on length: a 2-char app name is a substring of half the
        # sentences anyone might say.
        score = 62.0
    else:
        ratio = SequenceMatcher(None, query, name).ratio()
        if ratio < 0.62:
            return 0.0
        score = ratio * 58.0

    # Prefer the tighter match: "Photos" over "View Photos: Adobe Express Photos".
    score -= min(12.0, (len(name) - len(query)) * 0.25)
    return max(score, 0.0)


def find_app(spoken_name: str):
    """Best (name, kind, target) for a spoken app name, or None."""
    apps = get_apps()
    if not apps:
        return None

    query = _normalize(spoken_name)
    query = _normalize(_ALIASES.get(query, query))
    if not query:
        return None

    best = None
    best_score = 0.0
    for name, (kind, target) in apps.items():
        score = _score(query, _normalize(name))
        if score <= 0.0:
            continue
        if _NOISE.search(name):
            score -= 45.0
        if score > best_score:
            best_score, best = score, (name, kind, target)

    # Below this, matches are coincidences rather than intent.
    return best if best_score >= 45.0 else None


def launch_app(spoken_name: str) -> str:
    """Finds and launches an installed app by (possibly messy) name.
    Returns a user-facing status string either way — never raises."""
    if not get_apps():
        return (
            "I couldn't find any installed apps to search — app discovery may not "
            "be supported on this OS setup yet."
        )

    match = find_app(spoken_name)
    if match is None:
        # Maybe it was installed after the cache was written.
        match = _retry_after_refresh(spoken_name)
    if match is None:
        return f"I couldn't find an app called '{spoken_name}' installed on this system."

    name, kind, target = match
    return _launch(kind, target, name)


def _retry_after_refresh(spoken_name: str):
    global _APP_CACHE
    _APP_CACHE = None
    get_apps(refresh=True)
    return find_app(spoken_name)


def _launch(kind: str, target: str, name: str) -> str:
    try:
        if kind == _APPID:
            # The canonical way to start a Store app. explorer.exe exits 1 even
            # on success, so Popen-and-forget is correct here — don't check it.
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{target}"])
        elif sys.platform.startswith("win"):
            os.startfile(target)  # noqa
        elif sys.platform.startswith("darwin"):
            subprocess.Popen(["open", target])
        else:
            desktop_id = os.path.basename(target).replace(".desktop", "")
            subprocess.Popen(["gtk-launch", desktop_id])
        return f"Opening {name.title()}."
    except Exception as e:
        return f"Found {name} but couldn't open it: {e}"


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    all_apps = get_apps(refresh=True)
    print(f"Discovered {len(all_apps)} apps.\n")

    for probe in [
        "whatsapp", "whats app", "calculator", "calc", "notepad", "photos",
        "settings", "chrome", "vs code", "spotify", "sticky notes",
        "file explorer", "some app that does not exist",
    ]:
        result = find_app(probe)
        print(f"{probe:32} -> {result[0] if result else 'NO MATCH'}")

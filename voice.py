"""
Personal Assistant — Voice (speech out + speech in)

Speech OUT
    speak(text, language) queues text for playback and returns immediately, so
    the Tk UI never blocks. A single worker thread does the actual work, which
    also serialises playback — two replies can't talk over each other.

    Primary engine is edge-tts (Microsoft's neural voices): natural, free, and
    the only realistic way to get a Tamil voice on this machine, since Windows
    here ships only en-US SAPI voices (David / Zira). It needs internet.

    When edge-tts fails — offline, rate-limited, service moved — we fall back to
    offline SAPI via pyttsx3. That fallback is English-only by nature, so Tamil
    text spoken through it would come out as an American voice reading Tamil
    letters. Rather than produce that, Tamil falls back to *silence* and the
    caller is told (speak() returns nothing, but was_last_spoken() reports it) —
    the text is still on screen either way.

Speech IN
    listen() records one utterance from the mic, transcribe() runs it through
    faster-whisper. Whisper auto-detects the language and writes Tamil speech
    out in Tamil script, which is exactly what brain.py wants.

    Whisper runs on the CPU deliberately: the GPU is already holding the LLM and
    a 4GB card can't host both. "small" int8 on CPU takes roughly 2-4s for a
    short utterance, which is the price of Tamil actually working — "base" and
    "tiny" mangle it.

Everything degrades rather than raises. If a dependency is missing or the mic is
unavailable, the assistant keeps working as a text app.
"""

import asyncio
import ctypes
import os
import queue
import re
import tempfile
import threading

import settings
from config import (
    MIC_PAUSE_THRESHOLD,
    MIC_PHRASE_LIMIT,
    MIC_TIMEOUT,
    WHISPER_COMPUTE,
    WHISPER_DEVICE,
    WHISPER_MODEL,
)
from translate_utils import ENGLISH, TAMIL, TANGLISH

# Pictographs, symbols, transport, flags, dingbats, and the variation selector
# that trails many emoji.
_EMOJI = re.compile(
    "[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff️←-⇿]"
)

def _voice_for(language: str) -> str:
    """Read live from settings, not captured at import — the user can change
    voices from the Settings panel and the very next reply should use the new
    one, without a restart.

    Tanglish uses the English voice: it's mostly English phonemes with Tamil
    words mixed in, and a Tamil voice mangles the English parts.
    """
    if language == TAMIL:
        return settings.get("voice_tamil")
    return settings.get("voice_english")


# ── Speech out ─────────────────────────────────────────────────────────────────

_speak_queue: "queue.Queue" = queue.Queue()
_worker_started = False
_worker_lock = threading.Lock()

# Set False by the UI's speaker toggle.
enabled = True


def _ensure_worker():
    global _worker_started
    with _worker_lock:
        if not _worker_started:
            threading.Thread(target=_speech_worker, daemon=True).start()
            _worker_started = True


def speak(text: str, language: str = ENGLISH):
    """Queues text to be spoken. Returns immediately — never blocks the caller."""
    if not enabled or not text or not text.strip():
        return
    _ensure_worker()
    _speak_queue.put((_speakable(text), language, None))


def preview(voice_name: str, language: str = ENGLISH, text: str = None):
    """Speaks a sample in a specific voice, for the Settings panel.

    Deliberately ignores the mute toggle — you press Preview precisely because
    you want to hear something, and being silently ignored because the speaker
    is muted would read as a bug.
    """
    if text is None:
        text = (
            "வணக்கம்! இது என் குரல். உங்களுக்கு பிடிச்சிருக்கா?"
            if language == TAMIL
            else "Hey! This is what I sound like. What do you think?"
        )
    _ensure_worker()
    _speak_queue.put((_speakable(text), language, voice_name))


def stop():
    """Drops anything queued and cuts off the current utterance."""
    while True:
        try:
            _speak_queue.get_nowait()
            _speak_queue.task_done()
        except queue.Empty:
            break
    _stop_playback()


def _speech_worker():
    while True:
        text, language, voice_override = _speak_queue.get()
        try:
            if not _speak_edge(text, language, voice_override):
                _speak_sapi(text, language)
        except Exception:
            # Voice is a nicety; it must never take the app down.
            pass
        finally:
            _speak_queue.task_done()


def _speakable(text: str) -> str:
    """Strips the handful of characters that sound like garbage when read aloud.

    The system prompt already asks the model to avoid markdown, but small models
    slip asterisks and bullets in anyway, and "asterisk asterisk hello" is a
    jarring thing to hear.
    """
    for ch in ("*", "_", "`", "#", "•", "—"):
        text = text.replace(ch, " ")
    # Emoji survive on screen but are stripped here — edge-tts reads some of
    # them out by name ("smiling face with smiling eyes"), which is worse than
    # silence. The persona asks the model to avoid them; it doesn't always.
    text = _EMOJI.sub(" ", text)
    return " ".join(text.split())


def _speak_edge(text: str, language: str, voice: str = None) -> bool:
    """Neural TTS via edge-tts. Returns True if it actually spoke.

    voice overrides the configured one — used by the Settings panel's Preview
    button so you can hear a voice before committing to it.
    """
    try:
        import edge_tts
    except ImportError:
        return False

    voice = voice or _voice_for(language)
    rate = settings.get("voice_rate")
    path = None
    try:
        fd, path = tempfile.mkstemp(suffix=".mp3", prefix="ace_tts_")
        os.close(fd)

        async def synth():
            communicate = edge_tts.Communicate(text, voice, rate=rate)
            await communicate.save(path)

        asyncio.run(synth())

        # A zero-byte file means the service accepted the request but returned
        # no audio — treat that as failure so the fallback still gets a turn.
        if os.path.getsize(path) == 0:
            return False

        _play_file(path)
        return True
    except Exception:
        return False
    finally:
        if path:
            _try_remove(path)


def _speak_sapi(text: str, language: str) -> bool:
    """Offline fallback via Windows SAPI. English only — see module docstring."""
    if language == TAMIL:
        return False
    try:
        import pyttsx3
    except ImportError:
        return False
    try:
        # A fresh engine per utterance: pyttsx3's runAndWait() leaves a reused
        # engine in a state where later calls return instantly without speaking.
        engine = pyttsx3.init()
        engine.setProperty("rate", 185)
        engine.say(text)
        engine.runAndWait()
        engine.stop()
        return True
    except Exception:
        return False


# ── Audio playback (Windows MCI) ───────────────────────────────────────────────
#
# edge-tts hands back an mp3, and none of pygame / sounddevice / simpleaudio are
# installed here. Rather than add a dependency, drive Windows' own media control
# interface through ctypes — it plays mp3 natively and is what playsound wraps.

_mci_lock = threading.Lock()
_mci_alias = None


def _mci(command: str) -> int:
    winmm = ctypes.windll.winmm
    return winmm.mciSendStringW(ctypes.c_wchar_p(command), None, 0, None)


def _play_file(path: str):
    global _mci_alias
    if os.name != "nt":
        _play_file_posix(path)
        return

    alias = f"ace{threading.get_ident()}"
    with _mci_lock:
        _mci(f'close {alias}')
        # The path is quoted because temp dirs routinely contain spaces, and MCI
        # splits its command string on whitespace.
        if _mci(f'open "{path}" type mpegvideo alias {alias}') != 0:
            return
        _mci_alias = alias

    try:
        # "wait" blocks until playback finishes, which is what we want on the
        # worker thread — it's how utterances stay serialised.
        _mci(f'play {alias} wait')
    finally:
        with _mci_lock:
            _mci(f'close {alias}')
            if _mci_alias == alias:
                _mci_alias = None


def _stop_playback():
    if os.name != "nt":
        return
    with _mci_lock:
        if _mci_alias:
            _mci(f'stop {_mci_alias}')


def _play_file_posix(path: str):
    import shutil
    import subprocess

    for player in ("afplay", "mpg123", "ffplay", "aplay"):
        if shutil.which(player):
            args = [player, path]
            if player == "ffplay":
                args = [player, "-nodisp", "-autoexit", "-loglevel", "quiet", path]
            subprocess.run(args, check=False)
            return


def _try_remove(path: str):
    try:
        os.remove(path)
    except OSError:
        # Still locked by MCI on Windows occasionally; the OS reaps temp anyway.
        pass


def chime():
    """Short alert tone, played before a reminder is spoken."""
    try:
        if os.name == "nt":
            import winsound

            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        else:
            print("\a", end="", flush=True)
    except Exception:
        pass


# ── Speech in ──────────────────────────────────────────────────────────────────

_whisper = None
_whisper_lock = threading.Lock()


def preload_recognizer():
    """Loads the Whisper weights ahead of time, on a background thread.

    First load takes several seconds. Doing it at startup means the first time
    you actually press the mic button, it responds immediately instead of
    appearing to hang.
    """
    threading.Thread(target=_get_whisper, daemon=True).start()


def _get_whisper():
    global _whisper
    with _whisper_lock:
        if _whisper is None:
            from faster_whisper import WhisperModel

            _whisper = WhisperModel(
                WHISPER_MODEL, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE
            )
    return _whisper


def microphone_available() -> bool:
    try:
        import speech_recognition as sr

        return bool(sr.Microphone.list_microphone_names())
    except Exception:
        return False


def listen():
    """Records one spoken utterance. Returns WAV bytes, or None.

    Raises nothing — on any failure (no mic, silence, driver error) it returns
    None and the caller just carries on in text mode.
    """
    try:
        import speech_recognition as sr
    except ImportError:
        return None

    recognizer = sr.Recognizer()
    recognizer.pause_threshold = MIC_PAUSE_THRESHOLD
    try:
        with sr.Microphone() as source:
            # Without this, a noisy room reads as continuous speech and the
            # recorder never decides you've stopped talking.
            recognizer.adjust_for_ambient_noise(source, duration=0.4)
            audio = recognizer.listen(
                source, timeout=MIC_TIMEOUT, phrase_time_limit=MIC_PHRASE_LIMIT
            )
        return audio.get_wav_data()
    except Exception:
        return None


def transcribe(wav_bytes: bytes):
    """WAV bytes -> (text, whisper_language_code). Returns ("", None) on failure."""
    if not wav_bytes:
        return "", None

    path = None
    try:
        fd, path = tempfile.mkstemp(suffix=".wav", prefix="ace_stt_")
        with os.fdopen(fd, "wb") as f:
            f.write(wav_bytes)

        model = _get_whisper()
        # beam_size 5 is whisper's usual default; vad_filter drops leading and
        # trailing silence, which measurably cuts hallucinated filler on short
        # clips ("Thank you." on an empty recording is the classic one).
        segments, info = model.transcribe(path, beam_size=5, vad_filter=True)
        text = " ".join(segment.text.strip() for segment in segments).strip()
        return text, getattr(info, "language", None)
    except Exception:
        return "", None
    finally:
        if path:
            _try_remove(path)


if __name__ == "__main__":
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass

    print("Mic available:", microphone_available())
    print(f"English voice: {settings.get('voice_english')}")
    print(f"Tamil voice  : {settings.get('voice_tamil')}")
    speak("Hey, I'm Ace. Voice is working.", ENGLISH)
    speak("வணக்கம், நான் ஏஸ். நான் உங்களுக்கு உதவ தயாராக இருக்கிறேன்.", TAMIL)
    _speak_queue.join()

    print("\nSay something (any language)…")
    audio = listen()
    if audio:
        said, lang = transcribe(audio)
        print(f"Heard [{lang}]: {said!r}")
    else:
        print("Nothing recorded.")

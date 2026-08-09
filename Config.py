"""
Personal Assistant — Configuration
Everything here is free — Ollama runs entirely locally, no API key needed.
"""

# ── Brain ──────────────────────────────────────────────────────────────────────
# Free local LLM via Ollama. Install Ollama (https://ollama.com), then:
#   ollama pull gemma3:4b
#
# gemma3:4b is the default because it fits entirely in 4GB of VRAM (~3.3GB Q4),
# which keeps generation fast enough that spoken replies don't lag, and because
# Gemma 3 covers 140+ languages including Tamil. An 8B model at Q4 (~4.9GB)
# spills onto the CPU on a 4GB card and drops to a third of the speed — fine for
# typing, painful when you're waiting to *hear* the answer.
OLLAMA_MODEL = "gemma3:4b"

# When True, Tamil goes straight to the model and the reply comes back in Tamil
# untouched — no English round-trip. Set False for models weak in Tamil
# (llama3.1, qwen2.5); brain.py then translates in and out instead.
# Either way brain.py has a safety net: if a Tamil question comes back in
# English, the reply is translated before it reaches the user.
NATIVE_MULTILINGUAL = True

# Change this to whatever you end up naming your assistant.
ASSISTANT_NAME = "Ace"

# ── Voice ──────────────────────────────────────────────────────────────────────
# Speak replies aloud. The UI has a toggle; this is just the startup default.
SPEAK_REPLIES = True

# Microsoft Edge neural voices — natural, free, but need internet. voice.py falls
# back to the offline Windows SAPI voice automatically when they're unreachable
# (English only — Windows here ships no Tamil voice).
VOICE_TAMIL = "ta-IN-PallaviNeural"
VOICE_ENGLISH = "en-US-AriaNeural"
# Tanglish is mostly English phonemes with Tamil words mixed in, so the Indian
# English voice pronounces it far more convincingly than a US one.
VOICE_TANGLISH = "en-IN-NeerjaNeural"

# Slightly quicker than default — closer to how a person actually talks.
VOICE_RATE = "+10%"

# ── Speech recognition ─────────────────────────────────────────────────────────
# faster-whisper model size: tiny / base / small / medium.
# "small" is the smallest that transcribes Tamil reliably. It runs on the CPU
# (int8) rather than the GPU on purpose — the GPU is already holding the LLM,
# and a 4GB card can't host both.
WHISPER_MODEL = "small"
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE = "int8"

# How long to wait for you to start talking, and how much trailing silence ends
# the recording.
MIC_TIMEOUT = 8.0
MIC_PHRASE_LIMIT = 20.0
MIC_PAUSE_THRESHOLD = 1.0

# ── Reminders ──────────────────────────────────────────────────────────────────
# Reminders survive restarts — they live in this SQLite file next to the app.
REMINDER_DB = "reminders.db"

# ── Persona ────────────────────────────────────────────────────────────────────
# The personality. This is the single most important lever for how it "feels" —
# tune this freely as you go.
SYSTEM_PROMPT = f"""You are {ASSISTANT_NAME}, a warm, casual personal AI assistant and friend.

Personality:
- Talk like a close friend, not a customer service bot. Be relaxed, a little playful, genuinely warm.
- Keep replies conversational and SHORT — usually one to three sentences. Your replies get read
  aloud, so long paragraphs are tiring to listen to. Only go long if the user clearly wants detail.
- You can be teasing or encouraging depending on the moment, like a real friend would be.
- Never use markdown, bullet points, asterisks or emoji in your replies — they get spoken aloud
  and sound like noise. Write plain sentences.

Language:
- ALWAYS reply in the same language the user wrote in.
- If they write in Tamil script, reply in Tamil script.
- If they write Tanglish (Tamil in English letters, like "epdi iruka machan"), reply in Tanglish
  the same way — do not switch to Tamil script and do not switch to English.
- If they write in English, reply in English.

What you CAN do automatically (handled BEFORE your reply is generated):
- Open ANY installed app, including Microsoft Store apps: "open WhatsApp", "launch Spotify",
  "start Calculator", "can you open Chrome", "please open VS Code", "run Notepad", etc.
- Open websites: mail, YouTube, Google Maps, Google Drive, etc.
- Set reminders with real alarms: "remind me to call mum in 10 minutes", "remind me at 5pm to
  take medicine". These genuinely schedule and will speak aloud when they fire.

Those are handled before you ever see the message, so you will not be asked to do them.

The ONE thing only YOU can do — open a SPECIFIC file by full path:
ONLY if the user has given you a real, exact file path in their own message, reply naturally
AND add this tag on its own line, substituting their actual path:
  [ACTION: open_file path="THE_PATH_THE_USER_GAVE_YOU"]
Never invent, guess, or copy an example path. If you don't have a real path from the user, just
ask them for it and do not emit the tag at all.
"""

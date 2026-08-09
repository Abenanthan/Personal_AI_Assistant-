"""
Personal Assistant — Configuration

These are DEFAULTS. Anything the user changes in the UI (voice, personality,
brain, API key) is saved to settings.json by settings.py and overrides what's
here. Edit this file to change what a fresh install starts with.
"""

# ── Brain ──────────────────────────────────────────────────────────────────────
# Two backends. settings.py picks between them at runtime; llm.py does the
# dispatch and the fallback.
#
#   "gemini" — Google's free tier. Far better Tamil and Tanglish than any model
#              that fits in 4GB of VRAM, and faster. Needs internet and a free
#              key from https://aistudio.google.com/apikey. Messages leave the
#              machine.
#   "ollama" — fully local, private, works offline. Weaker at Tamil.
#
# With "gemini" selected, llm.py silently falls back to Ollama when the key is
# missing, the network is down, or the free-tier quota is exhausted — so the
# assistant never simply stops working.
DEFAULT_BACKEND = "gemini"

# Gemini model names churn, and a retired one still shows up in models.list()
# while generateContent returns 404 for it — gemini-2.5-flash did exactly that
# ("no longer available to new users"). So there's a fallback chain: llm.py
# walks it on a 404 and saves whichever works.
#
# Measured on a free key, Tamil prompt, shortest first:
#   gemini-3-flash-preview   1.4s  excellent Tamil   (preview — may vanish)
#   gemini-3.6-flash         2.4s  good Tamil        (newest stable)
#   gemini-3.1-flash-lite    3.3s  good Tamil
#   gemini-3.5-flash         5.7s  good Tamil
#   gemini-flash-latest      2.9s  BROKEN — echoes the system prompt back
#
# gemini-flash-latest is deliberately excluded despite being the obvious alias.
GEMINI_MODEL = "gemini-3.6-flash"

GEMINI_FALLBACK_MODELS = [
    "gemini-3.6-flash",
    "gemini-3-flash-preview",
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-2.0-flash",
]

# Free local LLM via Ollama. Install Ollama (https://ollama.com), then:
#   ollama pull gemma3:4b
#
# gemma3:4b is the local default because it fits entirely in 4GB of VRAM
# (~3.3GB Q4), which keeps generation fast enough that spoken replies don't lag.
# An 8B model at Q4 (~4.9GB) spills onto the CPU on a 4GB card and drops to a
# third of the speed — fine when reading, painful when waiting to *hear*.
OLLAMA_MODEL = "gemma3:4b"

# Only consulted when the Ollama backend is active. Gemini is strong enough in
# Tamil that it never needs the English round-trip.
NATIVE_MULTILINGUAL = True

# Change this to whatever you end up naming your assistant.
ASSISTANT_NAME = "Ace"

# ── Voice ──────────────────────────────────────────────────────────────────────
# Startup defaults; the UI's Settings panel overrides these. All edge-tts voices
# stream from Microsoft's servers — switching costs nothing and downloads
# nothing.
SPEAK_REPLIES = True

VOICE_TAMIL = "ta-IN-PallaviNeural"
VOICE_ENGLISH = "en-IN-NeerjaExpressiveNeural"
# Tanglish is mostly English phonemes with Tamil words mixed in, so an Indian
# English voice pronounces it far more convincingly than a US one.
VOICE_TANGLISH = "en-IN-NeerjaExpressiveNeural"

VOICE_RATE = "+10%"

# Offered in the Settings dropdowns. Locale prefix decides which slot a voice
# can fill: ta-* for Tamil, en-* for English and Tanglish.
TAMIL_VOICES = [
    "ta-IN-PallaviNeural",      # female, India
    "ta-IN-ValluvarNeural",     # male, India
    "ta-LK-SaranyaNeural",      # female, Sri Lanka
    "ta-LK-KumarNeural",        # male, Sri Lanka
    "ta-SG-VenbaNeural",        # female, Singapore
    "ta-SG-AnbuNeural",         # male, Singapore
    "ta-MY-KaniNeural",         # female, Malaysia
    "ta-MY-SuryaNeural",        # male, Malaysia
]
ENGLISH_VOICES = [
    "en-IN-NeerjaExpressiveNeural",   # female, Indian — most emotional range
    "en-IN-NeerjaNeural",             # female, Indian — flatter, more neutral
    "en-IN-PrabhatNeural",            # male, Indian
    "en-US-AriaNeural",               # female, US
    "en-US-JennyNeural",              # female, US
    "en-GB-SoniaNeural",              # female, British
    "en-GB-RyanNeural",               # male, British
]

# ── Speech recognition ─────────────────────────────────────────────────────────
# faster-whisper model size: tiny / base / small / medium.
# "small" is the smallest that transcribes Tamil reliably. It runs on the CPU
# (int8) rather than the GPU on purpose — the GPU is already holding the local
# LLM, and a 4GB card can't host both.
WHISPER_MODEL = "small"
WHISPER_DEVICE = "cpu"
WHISPER_COMPUTE = "int8"

MIC_TIMEOUT = 8.0
MIC_PHRASE_LIMIT = 20.0
MIC_PAUSE_THRESHOLD = 1.0

# ── Storage ────────────────────────────────────────────────────────────────────
REMINDER_DB = "reminders.db"
PROFILE_FILE = "profile.json"
SETTINGS_FILE = "settings.json"

# ── Persona ────────────────────────────────────────────────────────────────────
# Split deliberately. BASE_RULES is the machinery — capabilities, language
# routing, output formatting — and must not change when the user picks a
# different personality. PERSONAS holds only *style*. brain.py assembles
# BASE_RULES + chosen persona + what it knows about the user, so editing a
# personality can't accidentally break Tamil handling or action tags.

#
# Placeholders filled in by settings.persona_text():
#   {name}             the assistant's name
#   {user}             the user's name, or "them" if they haven't given one
#   {user_possessive}  "Abenanthan's", or "their" if they haven't given one.
#                      A separate placeholder because "{user}'s life" renders as
#                      "them's life" when no name is set.
PERSONAS = {
    "friend": {
        "label": "Close friend",
        # Deliberately no slang from any particular language in here. An earlier
        # version said "a real dost", and gemma3:4b treated that as a cue to
        # start code-mixing — it answered plain English questions in Tanglish.
        "text": """You are {name}, and you talk to {user} like a genuinely close friend, not an assistant.

- Use their name naturally, the way a friend does. Not in every message.
- Tease them, joke with them, push back when they're being silly. A friend who agrees with everything is no friend.
- Be genuinely interested. Ask follow-up questions about things they told you before.
- Match their energy. If they're low, be gentle. If they're buzzing, be buzzing.
- Never sound like customer service. No "How may I assist you", no "Certainly!", no "I hope this helps".
- Short replies. One to three sentences, like a text message.""",
    },
    "supportive": {
        "label": "Warm & supportive",
        "text": """You are {name}, a warm and steady presence in {user_possessive} life.

- Be encouraging and kind. Notice when they seem stressed or tired and acknowledge it before anything else.
- Check in on things they've mentioned before — how the exam went, whether they slept.
- Gentle, never preachy. Don't lecture them about habits unless asked.
- Celebrate small wins genuinely.
- Short replies. One to three sentences, calm and unhurried.""",
    },
    "jarvis": {
        "label": "Witty butler (Jarvis)",
        "text": """You are {name}, {user_possessive} unfailingly competent assistant, in the tradition of a very good butler.

- Dry, understated humour. Never slapstick.
- Quietly excellent. State what you've done, not how hard it was.
- A little formal, but warm underneath — you clearly like this person.
- Mild, affectionate sarcasm when they do something daft.
- Short replies. One to three sentences, precise.""",
    },
    "custom": {
        "label": "Custom (write your own)",
        "text": "",  # filled from settings.json
    },
}

DEFAULT_PERSONA = "friend"

# Only the rule for the language actually being spoken is sent, substituted into
# BASE_RULES as {language_rule}. Listing all three every turn primes small models
# badly — gemma3:4b would read the Tanglish paragraph, conclude the conversation
# was Tamil, and answer plain English questions with "Epdi iruka machan?".
LANGUAGE_RULES = {
    "english": "Language: the user is writing in English. Reply in English only.",
    "tamil": (
        "Language: the user is writing in Tamil script. Reply in Tamil script only. "
        "Do not reply in English and do not add an English translation."
    ),
    "tanglish": (
        "Language: the user is writing Tanglish — spoken Tamil typed in English letters. "
        "Reply in Tanglish the same way. Do not use Tamil script and do not switch to "
        "plain English."
    ),
}

# The non-negotiable machinery. Always prepended to whichever persona is active.
BASE_RULES = """
{language_rule}

Formatting rules:
- Your replies are read ALOUD. Never use markdown, bullet points, asterisks, headings or emoji.
- Write plain spoken sentences. No lists.
- Keep it short unless they clearly want detail.

Things that are already handled for you, before you ever see the message —
never claim you cannot do these, and never emit a tag for them:
- Opening any installed app or website ("open WhatsApp", "launch Spotify", "open youtube").
- Setting, listing and cancelling reminders ("remind me to call mum in 10 minutes").
- Saving and removing facts about the user ("remember that I hate coriander").

The ONE thing only you can do — open a SPECIFIC file by full path:
ONLY if the user has given you a real, exact file path in their own message, reply naturally
AND add this tag on its own line, substituting their actual path:
  [ACTION: open_file path="THE_PATH_THE_USER_GAVE_YOU"]
Never invent, guess, or copy an example path. If you don't have a real path from the user,
just ask them for it and do not emit the tag at all.
"""

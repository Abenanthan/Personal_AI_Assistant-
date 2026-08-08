"""
Personal Assistant — Brain
Wraps a local Ollama model with conversation history and a persona system prompt.

Language handling: chaining multiple LLM calls to detect+translate was too
unreliable with a small local model — errors compounded at every hop and
produced nonsense. Language detection is now a simple keyword/script check
(deterministic, fast, no LLM round-trip), and translation uses a dedicated
free translation service (deep-translator, wraps Google Translate, no API
key) instead of asking the LLM to translate. The LLM is only ever used for
what it's actually good at: the English conversation itself.
"""

import re

import ollama
from deep_translator import GoogleTranslator
from indic_transliteration import sanscript

from config import SYSTEM_PROMPT

ACTION_PATTERN = re.compile(r"\[ACTION:\s*(\w+)(.*?)\]", re.IGNORECASE)
ACTION_ARG_PATTERN = re.compile(r'(\w+)="([^"]*)"')

TAMIL_SCRIPT_RE = re.compile(r"[\u0B80-\u0BFF]")

# Substrings (not whole words) so common misspellings/variants still match,
# e.g. "iruuka" and "irukka" both contain "iru". Extend this list freely —
# it only needs to catch a couple of words per sentence to work.
TANGLISH_MARKERS = [
    "iru", "theriy", "epud", "eppad", "vanak", "nalla", "seri", "romba",
    "yaru", "enga", "poga", "vaanga", "sollu", "solra", "venam", "illa",
    "kudu", "pannu", "vera", "enna", "unaku", "unga", "ungal", "naan",
    "appa", "amma", "anna", "akka", "machi", "da", "di",
]


class Brain:
    def __init__(self, model: str):
        self.model = model
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]

    def set_model(self, model: str):
        self.model = model

    def reply(self, user_text: str):
        """Returns (spoken_text, actions)."""
        lang = _detect_language(user_text)
        english_text = _translate_in(user_text, lang)

        self.history.append({"role": "user", "content": english_text})
        response = ollama.chat(model=self.model, messages=self.history)
        raw_reply = response["message"]["content"]
        self.history.append({"role": "assistant", "content": raw_reply})

        clean_text, actions = _extract_actions(raw_reply)

        if lang != "english":
            clean_text = _translate_out(clean_text, lang)

        return clean_text.strip(), actions

    def reset(self):
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]


def _detect_language(text: str) -> str:
    if TAMIL_SCRIPT_RE.search(text):
        return "tamil"
    lowered = text.lower()
    if any(marker in lowered for marker in TANGLISH_MARKERS):
        return "tanglish"
    return "english"


def _translate_in(text: str, lang: str) -> str:
    if lang == "english":
        return text
    source = "ta" if lang == "tamil" else "auto"
    try:
        return GoogleTranslator(source=source, target="en").translate(text) or text
    except Exception:
        return text  # fail safe — worst case the LLM sees the original text


def _translate_out(text: str, lang: str) -> str:
    try:
        tamil_text = GoogleTranslator(source="en", target="ta").translate(text)
    except Exception:
        return text  # fail safe — reply in English rather than crash

    if lang == "tamil":
        return tamil_text

    # tanglish: transliterate Tamil script back to Roman letters
    try:
        return sanscript.transliterate(tamil_text, sanscript.TAMIL, sanscript.ITRANS)
    except Exception:
        return tamil_text


def _extract_actions(text: str):
    actions = []
    for match in ACTION_PATTERN.finditer(text):
        action_type = match.group(1).lower()
        args_str = match.group(2)
        args = dict(ACTION_ARG_PATTERN.findall(args_str))
        actions.append({"type": action_type, "args": args})

    clean_text = ACTION_PATTERN.sub("", text)
    return clean_text, actions
"""
Personal Assistant — Brain

Assembles the prompt, keeps conversation history, and parses out [ACTION: ...]
tags so the task layer can act on them. The actual model call lives in llm.py,
which decides between Gemini and Ollama.

The system prompt is rebuilt on every turn from three parts:

    personality  (settings.persona_text)   — style only, user-switchable
    base rules   (config.BASE_RULES)       — language + formatting + capabilities
    what it knows (profile.as_prompt_block) — facts the user asked it to remember

Rebuilt rather than cached because all three can change mid-conversation: the
user can switch personality, edit their profile, or rename themselves in the
Settings panel, and the next reply should reflect that immediately.

Language note
-------------
Gemini handles Tamil and Tanglish well enough to need no help. The local models
don't, so the Tanglish scaffolding below (an explicit hint plus few-shot example
turns) is applied ONLY when Ollama is answering. It was tuned against
gemma3:4b — see the comments on TANGLISH_HINT for what was tried and rejected.

Either backend gets the same safety net: if the user wrote Tamil and the reply
comes back without Tamil script, it's translated before it reaches them.
"""

import re

import config
import llm
import profile
import settings
from translate_utils import ENGLISH, TAMIL, TANGLISH, detect, to_english, to_tamil

TAMIL_HINT = "பயனர் தமிழில் எழுதுகிறார். தமிழிலேயே பதிலளிக்கவும்."

# Tuned by testing against gemma3:4b. A bare "reply in Tanglish" fails — the
# model sees Latin letters, decides the conversation is English, and answers in
# English. An example sentence *inside the instruction* fails worse: it gets
# copied back word for word instead of treated as style.
#
# Transliterating a Tamil-script reply back to Latin was also tried and
# abandoned: indic-transliteration renders "இருக்கேன்" as "irughgheன", because
# Tamil doesn't mark voiced consonants and Tamil-only letters pass through
# untouched. Unreadable.
TANGLISH_HINT = (
    "IMPORTANT: the message below is Tanglish — spoken Tamil typed in English "
    "letters (naan, nee, epdi, irukken, konjam, romba, nalla, pannu, seri). "
    "Write your reply the same way: Tamil words spelled out in English letters. "
    "Do NOT reply in plain English. Do NOT use Tamil script. No emoji. "
    "Those words are only a style guide — answer what is actually being asked."
)

# Style carried by example *turns* rather than by text inside the instruction.
# As conversation history these read as "this is how we talk here" instead of
# "here is a sentence to repeat", which is what stopped the parroting.
TANGLISH_EXAMPLES = [
    {"role": "user", "content": "enna panra?"},
    {"role": "assistant", "content": "Naan summa ready ah irukken. Nee sollu, enna help venum?"},
    {"role": "user", "content": "enakku thookam varala"},
    {"role": "assistant", "content": "Ayyo, thookam varalaya? Phone ah kaila vechuko, konjam neram kann moodi padu. Sari aidum."},
]

ACTION_PATTERN = re.compile(r"\[ACTION:\s*(\w+)(.*?)\]", re.IGNORECASE)
ACTION_ARG_PATTERN = re.compile(r'(\w+)="([^"]*)"')

# How many past messages to keep. Bounded so a long session can't push the
# local model past its context window or run up Gemini token use.
MAX_HISTORY = 20


class Brain:
    def __init__(self, model: str = None):
        # model is accepted for the UI's picker, which only ever selects Ollama
        # models. Gemini's model name lives in settings.
        if model:
            settings.set("ollama_model", model)
        self.history = []

    def set_model(self, model: str):
        settings.set("ollama_model", model)
        self.reset()

    def reply(self, user_text: str):
        """Returns (text, actions, language). Runs on a background thread."""
        language = detect(user_text)
        using_ollama = llm.available_backend() == "ollama"

        # The English round-trip is a local-model crutch. Gemini never needs it.
        translating = (
            language == TAMIL and using_ollama and not config.NATIVE_MULTILINGUAL
        )
        model_text = to_english(user_text) if translating else user_text

        self.history.append({"role": "user", "content": model_text})
        self._trim()

        raw_reply = llm.chat(
            self._outgoing(language, using_ollama), self._system_prompt(language)
        )
        self.history.append({"role": "assistant", "content": raw_reply})

        clean_text, actions = _extract_actions(_strip_role_header(raw_reply))
        clean_text = clean_text.strip()

        # They asked in Tamil, so they get Tamil back — whether that's because
        # we're translating by design, or because the model answered in English
        # when it shouldn't have.
        if language == TAMIL and detect(clean_text) != TAMIL:
            clean_text = to_tamil(clean_text)

        return clean_text, actions, language

    def reset(self):
        self.history = []

    # ── Prompt assembly ────────────────────────────────────────────────────────

    def _system_prompt(self, language: str) -> str:
        rule = config.LANGUAGE_RULES.get(language, config.LANGUAGE_RULES[ENGLISH])
        return (
            settings.persona_text()
            + "\n"
            + config.BASE_RULES.replace("{language_rule}", rule)
            + profile.as_prompt_block()
        )

    def _outgoing(self, language: str, using_ollama: bool):
        """History with a one-off language nudge folded into the last user turn.

        The hint goes *before* the message rather than after so the user's
        actual question is the last thing the model reads — with the hint
        trailing, replies drift toward answering the instruction instead.

        It's a user turn rather than a trailing system message because a system
        message in final position makes small models echo a stray "assistant"
        role header at the top of their reply. Never stored in history, so it
        nudges this turn only.
        """
        if not using_ollama:
            # Gemini follows the language rule in BASE_RULES on its own; the
            # scaffolding below only makes its replies stiffer.
            return self.history

        hint = None
        examples = []
        if language == TANGLISH:
            hint, examples = TANGLISH_HINT, TANGLISH_EXAMPLES
        elif language == TAMIL and config.NATIVE_MULTILINGUAL:
            hint = TAMIL_HINT

        if hint is None:
            return self.history

        last = self.history[-1]
        return (
            examples
            + self.history[:-1]
            + [{"role": "user", "content": f"[{hint}]\n\n{last['content']}"}]
        )

    def _trim(self):
        if len(self.history) > MAX_HISTORY:
            self.history = self.history[-MAX_HISTORY:]


ROLE_HEADER_PATTERN = re.compile(r"^\s*(assistant|system|user)\s*:?\s*\n+", re.IGNORECASE)


def _strip_role_header(text: str) -> str:
    """Small local models sometimes echo a chat-template role header ("assistant\\n\\n")
    at the start of a reply. Drop it so it never reaches the user."""
    return ROLE_HEADER_PATTERN.sub("", text, count=1)


def _extract_actions(text: str):
    actions = []
    for match in ACTION_PATTERN.finditer(text):
        action_type = match.group(1).lower()
        args_str = match.group(2)
        args = dict(ACTION_ARG_PATTERN.findall(args_str))
        actions.append({"type": action_type, "args": args})
    clean_text = ACTION_PATTERN.sub("", text)
    return clean_text, actions


if __name__ == "__main__":
    import sys

    # The Windows console defaults to cp1252, which can't encode Tamil — printing
    # a Tamil reply would raise UnicodeEncodeError. The Tk UI is unaffected.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

    brain = Brain()
    print(f"Backend: {llm.available_backend()}   Persona: {settings.get('persona')}")
    print("Type 'quit' to stop.\n")
    while True:
        user_input = input("You: ")
        if user_input.lower() == "quit":
            break
        reply_text, reply_actions, reply_language = brain.reply(user_input)
        print(f"Ace [{reply_language} via {llm.last_backend()}]: {reply_text}")
        if reply_actions:
            print(f"  (actions: {reply_actions})")

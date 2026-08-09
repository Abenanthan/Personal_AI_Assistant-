"""
Personal Assistant — Brain

Wraps a local Ollama model with conversation history and a persona system prompt.
Also parses out [ACTION: ...] tags so the task layer can act on them.

Language note
-------------
There are two strategies, chosen by NATIVE_MULTILINGUAL in config.py.

  Native (default, for gemma3 / aya-expanse):
      Tamil goes to the model as Tamil and comes back as Tamil. Nothing is
      translated, so nothing is lost — the round-trip through English used to
      flatten tone badly ("konjam wait pannunga" and "please hold on a moment"
      are not the same sentence).

  Round-trip (for models weak in Tamil, e.g. llama3.1):
      Tamil script is translated to English on the way in and back on the way
      out. Lower quality, but better than a model producing broken Tamil.

Either way there's a safety net: if the user wrote Tamil and the reply comes
back in English anyway — which small models do when they lose the thread — the
reply is translated before it reaches the user. The user always gets their own
language back.

Tanglish (Tamil in Latin letters) is never translated in either mode. Google
Translate returns it unchanged and transliteration mangles it; see
translate_utils.py. It goes to the model as-is with a nudge to answer in kind.
"""

import re

import ollama

from config import NATIVE_MULTILINGUAL, SYSTEM_PROMPT
from translate_utils import TAMIL, TANGLISH, detect, to_english, to_tamil

# Tuned by testing. A bare "reply in Tanglish" fails — the model sees Latin
# letters, decides the conversation is English, and answers in English. An
# example sentence *inside the instruction* fails worse: gemma3:4b copies it
# back word for word instead of treating it as style.
#
# Transliterating a Tamil-script reply back to Latin was tried and abandoned:
# indic-transliteration renders "இருக்கேன்" as "irughgheன", because Tamil
# doesn't mark voiced consonants and the library leaves Tamil-only letters
# untouched. Unreadable. So Tanglish is generated directly.
TANGLISH_HINT = (
    "IMPORTANT: the message below is Tanglish — spoken Tamil typed in English "
    "letters (naan, nee, epdi, irukken, konjam, romba, nalla, pannu, seri). "
    "Write your reply the same way: Tamil words spelled out in English letters. "
    "Do NOT reply in plain English. Do NOT use Tamil script. No emoji. "
    "Those words are only a style guide — answer what is actually being asked."
)

# Style is carried by example *turns* rather than by text inside the
# instruction. As real conversation history these read as "this is how we talk
# here" instead of "here is a sentence to repeat", which is what stopped the
# verbatim parroting. Never stored — injected per request.
TANGLISH_EXAMPLES = [
    {"role": "user", "content": "enna panra?"},
    {"role": "assistant", "content": "Naan summa ready ah irukken. Nee sollu, enna help venum?"},
    {"role": "user", "content": "enakku thookam varala"},
    {"role": "assistant", "content": "Ayyo, thookam varalaya? Phone ah kaila vechuko, konjam neram kann moodi padu. Sari aidum."},
]
TAMIL_HINT = "பயனர் தமிழில் எழுதுகிறார். தமிழிலேயே பதிலளிக்கவும்."

ACTION_PATTERN = re.compile(r"\[ACTION:\s*(\w+)(.*?)\]", re.IGNORECASE)
ACTION_ARG_PATTERN = re.compile(r'(\w+)="([^"]*)"')

# How many past messages to keep, excluding the system prompt. A 4GB card holds
# a small context window, and letting history grow without bound eventually
# pushes the model into swapping or silently dropping the persona.
MAX_HISTORY = 16

# Generation options. num_predict caps runaway replies — the persona asks for
# short answers, but a cap means a rambling model can't leave you waiting on
# audio that never ends.
OPTIONS = {
    "temperature": 0.7,
    "num_ctx": 4096,
    "num_predict": 320,
}


class Brain:
    def __init__(self, model: str):
        self.model = model
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]

    def set_model(self, model: str):
        self.model = model
        self.reset()

    def reply(self, user_text: str):
        """Returns (spoken_text, actions, language). Runs on a background thread."""
        language = detect(user_text)
        translating = language == TAMIL and not NATIVE_MULTILINGUAL
        model_text = to_english(user_text) if translating else user_text

        self.history.append({"role": "user", "content": model_text})
        self._trim()

        response = ollama.chat(
            model=self.model, messages=self._outgoing(language), options=OPTIONS
        )
        raw_reply = response["message"]["content"]
        self.history.append({"role": "assistant", "content": raw_reply})

        clean_text, actions = _extract_actions(_strip_role_header(raw_reply))
        clean_text = clean_text.strip()

        # Safety net: the user asked in Tamil, so they get Tamil back — whether
        # that's because we're translating by design, or because the model
        # answered in English when it shouldn't have.
        if language == TAMIL and detect(clean_text) != TAMIL:
            clean_text = to_tamil(clean_text)

        return clean_text, actions, language

    def reset(self):
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]

    def _outgoing(self, language: str):
        """History with a one-off language nudge folded into the last user turn.

        The hint is inlined rather than appended as a trailing system message:
        a system message in final position makes small models echo a stray
        "assistant" role header at the top of their reply. It's also not stored
        in history, so it nudges this turn only.

        It goes *before* the message rather than after so the user's actual
        question is the last thing the model reads — with the hint trailing,
        replies drift toward answering the instruction instead of the question.
        """
        hint = None
        examples = []
        if language == TANGLISH:
            hint, examples = TANGLISH_HINT, TANGLISH_EXAMPLES
        elif language == TAMIL and NATIVE_MULTILINGUAL:
            hint = TAMIL_HINT

        if hint is None:
            return self.history

        last = self.history[-1]
        return (
            self.history[:1]
            + examples
            + self.history[1:-1]
            + [{"role": "user", "content": f"[{hint}]\n\n{last['content']}"}]
        )

    def _trim(self):
        if len(self.history) > MAX_HISTORY + 1:
            # Index 0 is the system prompt and must never be dropped.
            self.history = [self.history[0]] + self.history[-MAX_HISTORY:]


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

    from config import OLLAMA_MODEL

    # The Windows console defaults to cp1252, which can't encode Tamil — printing
    # a Tamil reply would raise UnicodeEncodeError. The Tk UI is unaffected.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass

    brain = Brain(model=OLLAMA_MODEL)
    print(f"Talking to {OLLAMA_MODEL}. Type 'quit' to stop.")
    while True:
        user_input = input("You: ")
        if user_input.lower() == "quit":
            break
        reply_text, reply_actions, reply_language = brain.reply(user_input)
        print(f"Assistant [{reply_language}]: {reply_text}")
        if reply_actions:
            print(f"  (actions: {reply_actions})")

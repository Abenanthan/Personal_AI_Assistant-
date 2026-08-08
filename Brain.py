"""
Personal Assistant — Brain
Wraps a local Ollama model with conversation history and a persona system prompt.
Also parses out [ACTION: ...] tags so the task layer can act on them.

Language note: The previous pipeline tried to detect Tamil/Tanglish and translate
in/out via the LLM, but small local models cannot reliably follow the strict
format required (LANG:/ENGLISH: blocks), producing mixed Tamil+English garbage.
The approach is removed. The model receives the user's raw text; if the model
itself understands Tamil or Tanglish it can respond naturally, but we no longer
force extra round-trips that break output quality.
"""

import re

import ollama

from config import SYSTEM_PROMPT

ACTION_PATTERN = re.compile(r"\[ACTION:\s*(\w+)(.*?)\]", re.IGNORECASE)
ACTION_ARG_PATTERN = re.compile(r'(\w+)="([^"]*)"')


class Brain:
    def __init__(self, model: str):
        self.model = model
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]

    def reply(self, user_text: str):
        """Returns (spoken_text, actions). Runs on a background thread."""
        self.history.append({"role": "user", "content": user_text})
        response = ollama.chat(model=self.model, messages=self.history)
        raw_reply = response["message"]["content"]
        self.history.append({"role": "assistant", "content": raw_reply})

        clean_text, actions = _extract_actions(raw_reply)
        return clean_text.strip(), actions

    def reset(self):
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]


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
    from config import OLLAMA_MODEL
    brain = Brain(model=OLLAMA_MODEL)
    print("Talking to the model. Type 'quit' to stop.")
    while True:
        user_input = input("You: ")
        if user_input.lower() == "quit":
            break
        reply_text, reply_actions = brain.reply(user_input)
        print(f"Assistant: {reply_text}")
        if reply_actions:
            print(f"  (actions: {reply_actions})")
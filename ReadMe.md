# Personal Assistant — Phase A

A real desktop chat window (CustomTkinter) talking to a free local LLM (Ollama),
with a bilingual (Tamil/English) friend persona. No voice yet — typed chat only.
Phase B adds real-time speech input, Phase C adds voice output.

## Setup

1. Install [Ollama](https://ollama.com) (free desktop app, separate from pip).
2. Pull a model:
   ```bash
   ollama pull llama3.1
   ```
3. Create a virtual environment and install Python dependencies:
   ```bash
   python3 -m venv venv
   source venv/bin/activate      # Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. Run it:
   ```bash
   python main.py
   ```

A chat window opens. Type in Tamil, English, or a mix — the assistant should follow along naturally.

## Try it out

- "hi, how are you" — casual English reply
- "epdi irukka?" or Tamil script — should reply in Tamil
- "open my mail" — should actually open Gmail in your browser
- "remind me to drink water in 20 minutes" — currently a stub reply; full reminders land in Phase D

## How the action system works

The LLM is told (in `config.py`'s `SYSTEM_PROMPT`) that it can tag a reply with something like:
```
[ACTION: open_mail]
[ACTION: open_file path="C:/Users/you/notes.txt"]
[ACTION: set_reminder text="drink water" time="in 20 minutes"]
```
`brain.py` strips these tags out of the spoken/displayed text and hands them to `tasks.py`,
which actually performs them. This means adding a new capability later is just:
1. Mention it in the system prompt so the LLM knows it can request it.
2. Add a branch for it in `tasks.py`.

## File overview

| File | Purpose |
|---|---|
| `config.py` | Model choice, assistant name, personality system prompt |
| `brain.py` | Talks to Ollama, keeps conversation history, extracts action tags |
| `tasks.py` | Executes actions (open mail, open file; reminders stubbed) |
| `ui.py` | CustomTkinter chat window |
| `main.py` | Entry point |

## Rename it

Change `ASSISTANT_NAME` in `config.py` — the window title and its self-introduction both update automatically.

## What's next

- **Phase B**: swap typed input for real-time voice using VAD (`webrtcvad`/`silero-vad`) + `faster-whisper`.
- **Phase C**: add spoken replies via `edge-tts`/`pyttsx3`, with a voice picker in a settings panel.
- **Phase D**: real reminders (SQLite + APScheduler) replacing today's stub, plus a reminders panel in the UI.
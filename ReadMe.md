# Personal Assistant

A desktop voice assistant that runs entirely on your own machine. It talks to a
free local LLM (Ollama), speaks and listens in **Tamil, Tanglish and English**,
opens any installed app including Microsoft Store apps, and sets real reminders
that go off out loud.

## Setup

1. Install [Ollama](https://ollama.com) (free desktop app, separate from pip).
2. Pull the model:
   ```bash
   ollama pull gemma3:4b
   ```
3. Create a virtual environment and install Python dependencies:
   ```bash
   python -m venv venv
   venv\Scripts\activate          # macOS/Linux: source venv/bin/activate
   pip install -r requirements.txt
   ```
4. Run it:
   ```bash
   python main.py
   ```

## Try it out

- Press **🎙** and say something in Tamil — it transcribes, answers in Tamil, and
  speaks the reply in a Tamil voice.
- "வணக்கம், எப்படி இருக்க?" — replies in Tamil, no translation round-trip.
- "open whatsapp" / "launch calculator" / "chrome thora" — actually opens them.
- "remind me to drink water in 20 minutes" — really schedules it; it chimes and
  speaks when it fires, even if the window is minimised or the app was restarted.
- "what are my reminders" / "cancel my reminders".
- **🔊** in the header mutes spoken replies.

## Why the model is `gemma3:4b`

It fits entirely in 4GB of VRAM (~3.3GB at Q4), so generation stays around
4-5 seconds. An 8B model at Q4 (~4.9GB) spills onto the CPU on a 4GB card and
takes three times as long — fine when you're reading, painful when you're
waiting to *hear* the answer. Gemma 3 also covers 140+ languages including Tamil.

The UI's model picker lists whatever you've pulled, so you can install a second
model and switch live. If you have VRAM to spare, `aya-expanse:8b` is noticeably
stronger at Tamil and especially at Tanglish.

## Language handling

| Input | Path | Quality |
|---|---|---|
| English | straight through | good |
| Tamil script | straight to the model, reply comes back in Tamil | good |
| Tanglish (`epdi iruka machan`) | straight to the model with a style hint | rough — see below |

**Tamil script is the strong path.** Set `NATIVE_MULTILINGUAL = False` in
`config.py` to fall back to the old translate-in/translate-out round-trip, which
you'd want for a model weak in Tamil (llama3.1, qwen2.5). Either way there's a
safety net: if you ask in Tamil and the model answers in English anyway, the
reply is translated before you see it.

**Tanglish is the weak path**, and it's a model limitation rather than a
prompting one. `gemma3:4b` understands Tanglish reasonably but generates it
poorly, producing sentences like "Enakku need edhu?". Two alternatives were
tried and rejected:

- *Transliterating a Tamil-script reply back to Latin* — `indic-transliteration`
  renders "இருக்கேன்" as "irughgheன", because Tamil doesn't mark voiced
  consonants and Tamil-only letters pass through untouched. Unreadable.
- *Giving the model an example Tanglish sentence in the instruction* — it copies
  the example back word for word instead of using it as style.

What's there now (vocabulary cues plus few-shot example *turns*) is the best of
the options tested. Speaking Tamil rather than typing Tanglish sidesteps it
entirely: Whisper transcribes speech into Tamil script, which is the good path.

## Voice

- **Out**: `edge-tts` neural voices, because Windows ships only `en-US` SAPI
  voices here — there is no offline Tamil voice available. Needs internet.
  Falls back to offline SAPI automatically, which is English-only, so Tamil
  falls back to silence rather than an American voice reading Tamil letters.
- **In**: `faster-whisper` (`small`, int8, **on CPU** — the GPU is already
  holding the LLM and a 4GB card can't host both). `small` is the smallest size
  that transcribes Tamil reliably; `base` and `tiny` mangle it.

## How the action system works

Most commands never reach the LLM. `tasks.quick_match()` pattern-matches them
first, because small local models don't reliably self-trigger actions from
instructions alone:

- **Opening apps** — `app_launcher.py` merges `Get-StartApps` (which is what
  makes Store apps like WhatsApp, Calculator and Settings reachable — they have
  no `.lnk` file anywhere) with a Start Menu shortcut scan, then scores your
  spoken name against all ~200 entries rather than taking the first hit.
- **Reminders** — `reminders.py` parses the time with `dateparser`, stores it in
  SQLite and schedules it with APScheduler.

The LLM only emits an `[ACTION: ...]` tag for the one thing pattern matching
can't do — opening a specific file by path:
```
[ACTION: open_file path="C:/Users/you/notes.txt"]
```
`brain.py` strips the tag out of the spoken text and hands it to `tasks.py`.
Paths that don't exist on disk are rejected, since small models otherwise copy
the example path straight out of the system prompt.

## File overview

| File | Purpose |
|---|---|
| `config.py` | Model choice, assistant name, voice settings, personality prompt |
| `brain.py` | Talks to Ollama, keeps history, handles language routing, extracts action tags |
| `voice.py` | Text-to-speech and speech-to-text |
| `reminders.py` | Natural-language reminder parsing, scheduling, audio alerts |
| `app_launcher.py` | Discovers and launches installed apps, including Store apps |
| `tasks.py` | Intent matching for open/reminder commands; executes action tags |
| `translate_utils.py` | Tamil ↔ English translation and language detection |
| `ollama_utils.py` | Starts Ollama if it isn't running; lists installed models |
| `ui.py` | CustomTkinter chat window with mic and speaker controls |
| `main.py` | Entry point |

Every module runs standalone for debugging — `python reminders.py`,
`python app_launcher.py`, `python voice.py`, `python tasks.py`, `python brain.py`.

## Rename it

Change `ASSISTANT_NAME` in `config.py` — the window title and its
self-introduction both update automatically.
